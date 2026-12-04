import asyncio
import json
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

from silencio_set.accounts.errors import AuthError
from silencio_set.call_sheets.schemas import SheetPage, SheetView
from silencio_set.core.config import Settings
from silencio_set.crews.schemas import MemberPage
from silencio_set.diane.mcp import mcp_tools
from silencio_set.diane.runtime import QueryRuntime
from silencio_set.diane.tools import build_tools
from silencio_set.locations.schemas import LocationDetailsView
from silencio_set.plans.schemas import NextSession, SceneSchedulePage
from silencio_set.resources.custody_schemas import CheckoutPage
from silencio_set.resources.schemas import ReservationPage
from silencio_set.scripts.schemas import ScriptPage
from silencio_set.creative.schemas import CreativePage, CreativeView, SceneLookupPage
from silencio_set.creative.source_schemas import SourceAssessment
from test_crews import ready_user
from test_diane import ScriptedModel, call, message, services


def test_real_mcp_http_roundtrip_keeps_identity_validation_denials_and_evidence():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        business.plans.execute.return_value = None
        business.tasks.execute.side_effect = AuthError(404, 'NOT_FOUND', '任务不可见')
        model = ScriptedModel(message(calls=[call('next_shoot'),
            call('get_task', {'task_id':str(uuid4())}), call('list_tasks', {'crew_id':str(uuid4())})]),
            message('尚未安排；该任务不可见。'))
        async with mcp_tools(build_tools(business, user, crew, 'mcp-test')) as tools:
            result = await QueryRuntime(Settings(_env_file=None), model, tools).run('查一下', crew)
        assert [item.status for item in result.tools] == ['success', 'denied', 'invalid']
        assert result.tools[1].error_code == 'NOT_FOUND'
        assert result.sources[0].kind == 'plans'
        assert business.plans.execute.await_args.kwargs['crew_id'] == crew
        assert business.tasks.execute.await_count == 1
    asyncio.run(scenario())


def test_large_creative_records_remain_readable_through_mcp_with_explicit_pagination():
    async def scenario():
        business, user, crew, draft = services(), ready_user(), uuid4(), uuid4()
        note = '🎬' * 2000
        scene = dict(id=str(uuid4()), scene_number='03', location_text='走廊', production_note=note,
            characters=[dict(name='🎬' * 100) for _ in range(100)],
            resource_needs=[dict(name='🎬' * 100, unit='🎬' * 10, quantity=1, resource_type='equipment',
                resource_id=str(uuid4())) for _ in range(100)])
        business.creative.execute.return_value = CreativeView(id=draft, kind='breakdowns', source_id=uuid4(),
            version_no=1, review_status='draft', lock_version=1, reviewed_by=None, reviewed_at=None,
            items=[scene, dict(scene, scene_number='04')])
        target = dict(kind='breakdowns', object_id=str(draft))
        model = ScriptedModel(message(calls=[call('get_creative_draft', target)]),
            message(calls=[call('get_creative_draft', dict(target, text_page=2, preparation_page=2))]),
            message(calls=[call('get_creative_draft', dict(target, text_page=3, preparation_page=20))]),
            message('已读取第一场的制作备注，人物和需求仅查看了部分分页。'))
        async with mcp_tools(build_tools(business, user, crew, 'large-draft')) as tools:
            config = Settings(_env_file=None, diane_token_budget=100000, diane_max_context_bytes=128000)
            result = await QueryRuntime(config, model, tools).run('读第一场制作备注', crew)
        assert result.status == 'completed'
        assert [item.status for item in result.tools] == ['success'] * 3
        pages = [json.loads(model.calls[index][0][-1].content)['data'] for index in (1, 2, 3)]
        assert ''.join(page['items'][0]['production_note'] for page in pages) == note
        assert pages[0]['item_total'] == 2 and pages[0]['has_more']
        assert pages[0]['items'][0]['characters_total'] == 100
        assert len(pages[0]['items'][0]['characters']) == 5
        assert pages[0]['items'][0]['resource_needs_has_more']
        assert not pages[-1]['items'][0]['resource_needs_has_more']
        assert pages[-1]['items'][0]['text_page_count'] == 3
    asyncio.run(scenario())


def test_storyboard_lookup_resolves_scene_and_reads_board_within_default_budget():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        script, source, breakdown, scene, board = (uuid4() for _ in range(5))
        summary = dict(id=board, kind='storyboards', source_id=scene, version_no=1,
            review_status='draft', lock_version=1, reviewed_by=None, reviewed_at=None)
        business.creative.execute.side_effect = [
            SceneLookupPage(page=1, has_more=False, items=[dict(scene_revision_id=scene, breakdown_id=breakdown,
                breakdown_version_no=1, script_id=script, script_title='雨停之前',
                script_version_id=source, scene_number='03', location_text='走廊')]),
            CreativePage(items=[summary], total=1, page=1, page_size=10),
            CreativeView(**summary, items=[dict(shot_number='01', shot_size='全景', visual_content='走廊空镜')]),
            SourceAssessment(**summary, script_id=script, script_title='雨停之前', source_script_version_id=source,
                source_script_version_no=1, working_script_version_id=source, working_script_version_no=1,
                working_revision=1, status='current', latest_review=None),
        ]
        target = dict(kind='storyboards', object_id=str(board))
        model = ScriptedModel(message(calls=[call('find_creative_scenes', dict(keyword='走廊'))]),
            message(calls=[call('list_creative_versions', dict(kind='storyboards', source_id=str(scene)))]),
            message(calls=[call('get_creative_draft', target), call('get_creative_source_status', target)]),
            message('走廊场戏的第1版分镜为草稿，包含一个全景空镜。'))
        async with mcp_tools(build_tools(business, user, crew, 'board-test')) as tools:
            result = await QueryRuntime(Settings(_env_file=None), model, tools).run('走廊那场分镜怎么画的？', crew)
        assert result.status == 'completed' and len(model.calls) == 4
        assert [item.status for item in result.tools] == ['success'] * 4
        assert result.sources[-1].kind == 'storyboard' and result.sources[-1].record_id == board
        first = business.creative.execute.await_args_list[0]
        assert first.args == (user, 'find_scenes', 'board-test')
        assert first.kwargs == dict(crew_id=crew, kind='breakdowns', keyword='走廊', script_id=None, page=1, page_size=10)
    asyncio.run(scenario())


def test_creative_discovery_reads_working_script_draft_and_source_within_four_model_calls():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        script, source, draft, working = (uuid4() for _ in range(4))
        business.scripts.execute.return_value = ScriptPage(page=1, page_size=10, total=1, items=[
            dict(id=script, crew_id=crew, title='雨停之前', current_version_id=source, lock_version=1,
                created_at='2026-11-01T00:00:00Z', updated_at='2026-11-01T00:00:00Z')])
        summary = dict(id=draft, kind='breakdowns', source_id=source, version_no=2,
            review_status='confirmed', lock_version=3, reviewed_by=None, reviewed_at=None)
        business.creative.execute.side_effect = [
            CreativePage(items=[summary], total=1, page=1, page_size=10),
            CreativeView(**summary, items=[dict(id=str(uuid4()), scene_number='03', location_text='教学楼走廊')]),
            SourceAssessment(**summary, script_id=script, script_title='雨停之前',
                source_script_version_id=source, source_script_version_no=1,
                working_script_version_id=working, working_script_version_no=2,
                working_revision=2, status='review_required', latest_review=None),
        ]
        target = dict(kind='breakdowns', object_id=str(draft))
        model = ScriptedModel(message(calls=[call('list_scripts')]),
            message(calls=[call('list_creative_versions', dict(kind='breakdowns', source_id=str(source)))]),
            message(calls=[call('get_creative_draft', target), call('get_creative_source_status', target)]),
            message('拆解已确认，来源剧本已变更，需要复核。'))
        async with mcp_tools(build_tools(business, user, crew, 'creative-test')) as tools:
            result = await QueryRuntime(Settings(_env_file=None), model, tools).run('查一下拆解还能用吗？', crew)
        assert result.status == 'completed' and len(model.calls) == 4
        assert [item.status for item in result.tools] == ['success'] * 4
        assert result.sources[-1].kind == 'breakdown' and result.sources[-1].record_id == draft
        directory = json.loads(model.calls[1][0][-1].content)['data']
        assert directory['items'][0] == dict(id=str(script), title='雨停之前', current_version_id=str(source))
        basis = json.loads(model.calls[3][0][-1].content)['data']
        assert basis['review_status'] == 'confirmed' and basis['status'] == 'review_required'
        business.scripts.execute.assert_awaited_once_with(user, 'read', 'creative-test', crew_id=crew, page=1, page_size=10)
        assert all(item.kwargs['crew_id'] == crew for item in business.creative.execute.await_args_list)
    asyncio.run(scenario())


def test_resource_mcp_distinguishes_confirmed_reservations_from_overdue_checkouts():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        resource, booking, member = uuid4(), uuid4(), uuid4()
        start, end = '2026-11-07T08:00:00Z', '2026-11-07T10:00:00Z'
        business.resources.execute.side_effect = [
            ReservationPage(items=[dict(id=booking, crew_id=crew, resource_id=resource, applicant_member_id=member,
                starts_at=start, ends_at=end, quantity=2, status='confirmed', reviewed_by=member, reviewed_at=start,
                decision_note='内部审批备注', cancelled_by=None, cancelled_at=None, cancel_reason=None,
                lock_version=1, created_at=start, updated_at=start, allowed_actions=['cancel'])],
                total=1, page=1, page_size=10),
            CheckoutPage(items=[dict(id=uuid4(), crew_id=crew, resource_id=resource, reservation_id=booking,
                borrower_member_id=member, quantity=2, returned_quantity=1, outstanding_quantity=1,
                checked_out_at=start, expected_return_at=end, handled_by=member, lock_version=1, status='overdue')],
                total=1, page=1, page_size=10),
        ]
        args = {'resource_id': str(resource)}
        model = ScriptedModel(message(calls=[
            call('list_resource_reservations', {**args, 'status': 'confirmed'}),
            call('list_resource_checkouts', args),
        ]), message('有一条确认预约，其中实物借还有一件逾期未还。'))
        async with mcp_tools(build_tools(business, user, crew, 'resource-test')) as tools:
            result = await QueryRuntime(Settings(_env_file=None), model, tools).run('摄影机预约和归还了吗？', crew)
        assert result.status == 'completed'
        assert [(item.kind, item.record_id) for item in result.sources] == [
            ('resource_reservations', resource), ('resource_checkouts', resource)]
        reserved, loan = [json.loads(item.content)['data']['items'][0] for item in model.calls[1][0][-2:]]
        assert reserved['status'] == 'confirmed' and 'decision_note' not in reserved
        assert loan['status'] == 'overdue' and loan['outstanding_quantity'] == 1 and 'borrower_member_id' not in loan
        reservations, checkouts = business.resources.execute.await_args_list
        assert reservations.args == (user, 'reservations', 'resource-test')
        assert reservations.kwargs == dict(crew_id=crew, resource_id=resource, page=1, page_size=10, status='confirmed')
        assert checkouts.args == (user, 'checkout_list', 'resource-test')
        assert checkouts.kwargs == dict(crew_id=crew, resource_id=resource, page=1, page_size=10)
    asyncio.run(scenario())


def test_members_tool_uses_authorized_directory_total_not_calendar_or_page_size():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        business.crews.execute.return_value = MemberPage.model_validate({
            'items': [{'id': str(uuid4()), 'display_name': '摄影同学', 'role_codes': ['camera'],
                'status': 'active', 'lock_version': 1}],
            'total': 17, 'page': 1, 'page_size': 10})
        model = ScriptedModel(message(calls=[call('list_members'),
            call('list_members', {'crew_id': str(uuid4())})]), message('当前剧组有17名在组成员。'))
        async with mcp_tools(build_tools(business, user, crew, 'members-test')) as tools:
            result = await QueryRuntime(Settings(_env_file=None), model, tools).run('团队里有多少人？', crew)
        assert result.status == 'completed'
        assert result.sources[0].kind == 'members'
        assert [item.status for item in result.tools] == ['success', 'invalid']
        assert json.loads(model.calls[1][0][-2].content)['data']['total'] == 17
        business.crews.execute.assert_awaited_once_with(user, 'member.list', 'members-test',
            crew_id=crew, page=1, page_size=10)
        business.availability.execute.assert_not_awaited()
    asyncio.run(scenario())


def test_members_tool_preserves_directory_permission_denial():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        business.crews.execute.side_effect = AuthError(404, 'NOT_FOUND', '成员目录不可见')
        model = ScriptedModel(message(calls=[call('list_members')]), message('当前无权读取成员目录。'))
        async with mcp_tools(build_tools(business, user, crew, 'members-denied')) as tools:
            result = await QueryRuntime(Settings(_env_file=None), model, tools).run('成员名单', crew)
        assert result.tools[0].status == 'denied' and not result.sources
        business.availability.execute.assert_not_awaited()
    asyncio.run(scenario())


def test_production_tools_expose_authorized_call_sheet_and_location_summaries():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        plan, plan_version, sheet, version, location = (uuid4() for _ in range(5))
        business.plans.execute.return_value = NextSession(session_id=uuid4(), plan_id=plan,
            plan_name='首日拍摄', version_id=plan_version, version_no=1, scene_label='走廊', location_name='教学楼',
            starts_at='2026-11-06T22:00:00Z', ends_at='2026-11-06T22:45:00Z', review_reasons=[])
        day = SheetView(id=sheet, plan_id=plan, shooting_date='2026-11-07', current_published_version_id=version)
        session = {'scene_label': '走廊', 'starts_at': '2026-11-07T08:00:00Z',
            'ends_at': '2026-11-07T08:45:00Z', 'location_name': '教学楼', 'members': ['不应发给模型的名单']}
        business.call_sheets.execute.side_effect = [
            SheetPage(items=[day], total=1, page=1, page_size=10),
            SimpleNamespace(id=version, call_sheet=day, version_no=1, status='published',
                validity_status='review_required', source_current=False,
                gathering_at='2026-11-07T07:00:00Z', gathering_location='广播室门口',
                contact_note=None, notes=None,
                arrangement_snapshot={'sessions': [session] * 9, 'overnight_continuations': []}),
        ]
        business.locations.execute.return_value = SimpleNamespace(resource_id=location,
            resource_name='教学楼', resource_status='active', photos=[{'description': '不应发给模型的照片说明'}],
            details=LocationDetailsView(shooting_constraints='不占用消防通道'))
        model = ScriptedModel(message(calls=[call('next_shoot')]),
            message(calls=[call('list_call_sheets', {'plan_id': str(plan), 'shooting_date': '2026-11-07'})]),
            message(calls=[call('get_call_sheet', {'version_id': str(version)}),
                call('get_location_details', {'resource_id': str(location)})]),
            message('通告待复核。'))
        async with mcp_tools(build_tools(business, user, crew, 'production-test')) as tools:
            result = await QueryRuntime(Settings(_env_file=None), model, tools).run('下次拍摄的通告和场地条件', crew)
        assert result.status == 'completed' and len(model.calls) == 4
        assert [item.status for item in result.tools] == ['success'] * 4
        assert [(item.kind, item.record_id) for item in result.sources] == [
            ('plan_version', plan_version), ('plans', None), ('call_sheet', version), ('resource', location)]
        next_shoot = json.loads(model.calls[1][0][-1].content)['data']
        listing = json.loads(model.calls[2][0][-1].content)['data']
        detail, scout = [json.loads(item.content)['data'] for item in model.calls[3][0][-2:]]
        assert next_shoot['plan_id'] == str(plan) and next_shoot['shooting_date'] == '2026-11-07'
        assert business.call_sheets.execute.await_args_list[0].kwargs['shooting_date'] == date(2026, 11, 7)
        assert listing['items'][0]['current_published_version_id'] == str(version)
        assert detail['validity_status'] == 'review_required' and not detail['source_current']
        assert detail['gathering_location'] == '广播室门口'
        assert detail['session_total'] == 9 and len(detail['session_preview']) == 8
        assert 'members' not in detail['session_preview'][0]
        assert scout['photo_count'] == 1 and 'photos' not in scout
        assert all(item.kwargs['crew_id'] == crew for item in business.call_sheets.execute.await_args_list)
        business.locations.execute.assert_awaited_once_with(user, 'get', 'production-test', crew_id=crew, resource_id=location)
    asyncio.run(scenario())


def test_scene_schedule_evidence_links_to_the_exact_version_for_one_plan():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        version = uuid4()
        business.plans.execute.return_value = SceneSchedulePage(page=1, has_more=False, items=[
            NextSession(session_id=uuid4(), plan_id=uuid4(), plan_name='首日拍摄', version_id=version,
                version_no=2, scene_label='03 · 走廊', location_name='教学楼', starts_at='2026-11-07T08:00:00Z',
                ends_at='2026-11-07T08:45:00Z', review_reasons=['SCENE_SOURCE_CHANGED']),
        ])
        model = ScriptedModel(message(calls=[call('find_scene_schedule', {'keyword': ' 03 '})]),
            message('第 03 场排期需要复核。'))
        async with mcp_tools(build_tools(business, user, crew, 'scene-test')) as tools:
            result = await QueryRuntime(Settings(_env_file=None), model, tools).run('第 3 场什么时候拍？', crew)
        assert result.status == 'completed'
        assert [(item.kind, item.record_id) for item in result.sources] == [('plan_version', version)]
        data = json.loads(model.calls[1][0][-1].content)['data']
        assert data['items'][0]['review_reasons'] == ['SCENE_SOURCE_CHANGED']
        business.plans.execute.assert_awaited_once_with(user, 'find_scene_schedule', 'scene-test',
            crew_id=crew, keyword='03', page=1, page_size=10)
    asyncio.run(scenario())
