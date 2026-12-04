import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from silencio_set.accounts.errors import AuthError
from silencio_set.core.config import Settings
from silencio_set.creative.generation import GenerationRequest, generate, source_context
from silencio_set.creative import generation as module
from silencio_set.resources.repository import ResourceActor
from sqlalchemy.dialects import postgresql
from test_account_repository import fake_session_factory
from test_resources import EPOCH
from silencio_set.diane.service import DianeService
from test_crews import ready_user
from test_diane import ScriptedModel, call, message, services


@pytest.mark.parametrize('kind', ['breakdowns', 'storyboards'])
def test_generation_returns_editable_suggestions_without_business_writes(kind):
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        context = {'paragraphs': [{'number': 1, 'text': '林雨走进走廊。'}]}
        if kind == 'storyboards':
            context.update(scene={'scene_number': '03', 'characters': [{'name': '林雨'}]},
                resource_conditions_status='included',
                resource_conditions=[{'name': '走廊', 'shooting_constraints': '禁止烟雾'}])
        creative = SimpleNamespace(execute=AsyncMock(return_value=context))
        values = {'scenes': [dict(scene_number='01', location_text='走廊', source_start=1, source_end=1)]}
        if kind == 'storyboards':
            values = {'shots': [dict(shot_number='01', shot_size='全景', visual_content='林雨走进走廊', duration_seconds=5)]}
        model = ScriptedModel(message(calls=[call('draft_creative', values)]))
        diane = DianeService(Settings(_env_file=None), business, model)
        result = await generate(diane, creative, user, crew, kind,
            GenerationRequest(source_id=uuid4()), 'generation-test')
        assert result.run.status == 'completed' and len(result.items) == 1
        assert len(model.calls) == 1 and result.run.usage.total_tokens == 30
        if kind == 'storyboards':
            assert result.basis['characters'] == ['林雨']
            assert '禁止烟雾' in model.calls[0][0][-1].content
            assert result.basis['resource_conditions'][0]['shooting_constraints'] == '禁止烟雾'
        assert [entry.args[1] for entry in creative.execute.await_args_list] == ['generation_source'] * 2
        assert all(entry.kwargs['crew_id'] == crew for entry in creative.execute.await_args_list)
        business.creative.execute.assert_not_awaited()
    asyncio.run(scenario())


def test_generated_scene_cannot_reference_unselected_paragraphs():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        creative = SimpleNamespace(execute=AsyncMock(return_value={'paragraphs': [{'number': 1, 'text': '走廊'}]}))
        model = ScriptedModel(message(calls=[call('draft_creative', {'scenes': [
            dict(scene_number='01', location_text='走廊', source_start=1, source_end=4)]})]))
        result = await generate(DianeService(Settings(_env_file=None), business, model), creative,
            user, crew, 'breakdowns', GenerationRequest(source_id=uuid4()), 'generation-test')
        assert result.items == [] and result.run.status == 'failed'
        assert result.run.tools[0].error_code == 'INVALID_SOURCE_RANGE'
    asyncio.run(scenario())


def test_partial_breakdown_reports_unreferenced_paragraphs_without_double_counting_overlap():
    async def scenario():
        creative = SimpleNamespace(execute=AsyncMock(return_value={'paragraphs': [
            {'number': 1, 'text': '林雨走进走廊'}, {'number': 2, 'text': '林雨停在门口'}, {'number': 3, 'text': '周末打开门'},
        ]}))
        model = ScriptedModel(message(calls=[call('draft_creative', {'scenes': [
            dict(scene_number='01', location_text='走廊', source_start=1, source_end=2),
            dict(scene_number='02', location_text='门口', source_start=2, source_end=2),
        ]})]))
        result = await generate(DianeService(Settings(_env_file=None), services(), model), creative,
            ready_user(), uuid4(), 'breakdowns', GenerationRequest(source_id=uuid4()), 'coverage-test')
        assert result.run.status == 'completed'
        assert result.basis['selected_paragraph_count'] == 3
        assert result.basis['unreferenced_paragraphs'] == [3]
        assert '2／3段' in result.run.answer
    asyncio.run(scenario())


def test_generation_permission_denial_prevents_model_use():
    async def scenario():
        model = ScriptedModel()
        creative = SimpleNamespace(execute=AsyncMock(side_effect=AuthError(403, 'FORBIDDEN', '无编辑权限')))
        with pytest.raises(AuthError):
            await generate(DianeService(Settings(_env_file=None), services(), model), creative,
                ready_user(), uuid4(), 'breakdowns', GenerationRequest(source_id=uuid4()), 'generation-test')
        assert not model.calls
    asyncio.run(scenario())


@pytest.mark.parametrize('can_read_resources', [True, False])
def test_storyboard_context_includes_only_authorized_linked_resources(monkeypatch, can_read_resources):
    factory, session, _ = fake_session_factory()
    crew, resource_id, source_id = uuid4(), uuid4(), uuid4()
    permissions = {'script.read', 'scene.read', 'storyboard.read', 'storyboard.edit'}
    if can_read_resources:
        permissions.add('resource.read')
    actor = ResourceActor(uuid4(), frozenset(permissions), frozenset({'director'}), EPOCH)
    monkeypatch.setattr(module, 'resource_actor', AsyncMock(return_value=actor))
    scene = SimpleNamespace(id=source_id, script_version_id=uuid4(), source_start=1, source_end=2,
        scene_number='03', content={'location_text': '走廊'})
    monkeypatch.setattr(module, 'validate_source', AsyncMock(return_value=scene))
    monkeypatch.setattr(module, 'scene_links', AsyncMock(return_value={source_id: {
        'characters': [{'name': '林雨'}], 'resource_needs': [{'resource_id': str(resource_id), 'name': '教学楼走廊'}],
    }}))
    session.scalars.return_value = Mock(all=Mock(return_value=[SimpleNamespace(paragraph_no=1, text='林雨走进走廊')]))
    resource = SimpleNamespace(name='教学楼走廊', resource_type='location', status='available',
        total_quantity=1, unit='处', description='仅白天开放')
    session.execute.return_value = Mock(all=Mock(return_value=[(resource, SimpleNamespace(shooting_constraints='禁止使用烟雾机'))]))
    context = asyncio.run(source_context(SimpleNamespace(sessions=factory), uuid4(), crew,
        'storyboards', GenerationRequest(source_id=source_id)))
    assert context['scene']['characters'] == [{'name': '林雨'}]
    if can_read_resources:
        assert context['resource_conditions'][0]['shooting_constraints'] == '禁止使用烟雾机'
        sql = str(session.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
        assert 'resources.crew_id =' in sql and 'resources.id IN' in sql
    else:
        assert context['resource_conditions_status'] == 'permission_denied'
        assert context['resource_conditions'] == []
        session.execute.assert_not_awaited()


def test_revoked_resource_permission_discards_generation_result():
    async def scenario():
        business, user, crew = services(), ready_user(), uuid4()
        original = {'paragraphs': [{'number': 1, 'text': '走廊'}], 'resource_conditions_status': 'included',
            'resource_conditions': [{'name': '走廊', 'shooting_constraints': '禁止烟雾'}]}
        creative = SimpleNamespace(execute=AsyncMock(side_effect=[
            original, dict(original, resource_conditions_status='permission_denied', resource_conditions=[]),
        ]))
        model = ScriptedModel(message(calls=[call('draft_creative', {'shots': [
            dict(shot_number='01', shot_size='全景', visual_content='自然光走廊空镜')]})]))
        with pytest.raises(AuthError, match='FORBIDDEN'):
            await generate(DianeService(Settings(_env_file=None), business, model), creative, user, crew,
                'storyboards', GenerationRequest(source_id=uuid4()), 'generation-test')
    asyncio.run(scenario())
