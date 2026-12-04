"""Tool schemas contain business filters only. Identity is bound by the server."""
from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field, field_validator

from silencio_set.availability.schemas import QueryWindow
from silencio_set.call_sheets.domain import SHANGHAI
from silencio_set.changes.schemas import Category
from silencio_set.crews.schemas import clean_text
from silencio_set.diane.schemas import Evidence


class PageInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    page: int = Field(default=1, ge=1, le=100)


class TaskFilter(PageInput):
    status: Literal['pending', 'in_progress', 'pending_review', 'completed', 'cancelled'] | None = None


class TaskId(BaseModel):
    model_config = ConfigDict(extra='forbid')
    task_id: UUID


class ResourceId(BaseModel):
    model_config = ConfigDict(extra='forbid')
    resource_id: UUID


class VersionId(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version_id: UUID


class CallSheetFilter(PageInput):
    plan_id: UUID
    shooting_date: date | None = None


class SceneScheduleFilter(PageInput):
    keyword: str

    @field_validator('keyword')
    @classmethod
    def keyword_is_searchable(cls, value):
        return clean_text(value, 100)


class CreativeSceneFilter(SceneScheduleFilter):
    script_id: UUID | None = None


class ResourceWindow(QueryWindow):
    resource_id: UUID


class ResourcePage(PageInput):
    resource_id: UUID


class ReservationFilter(ResourcePage):
    status: Literal['pending', 'confirmed', 'rejected', 'cancelled'] | None = None


class CalendarWindow(QueryWindow):
    page: int = Field(default=1, ge=1, le=100)


class ChangeFilter(PageInput):
    category: Category


class CreativeId(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['breakdowns', 'storyboards']
    object_id: UUID


class CreativeFilter(PageInput):
    kind: Literal['breakdowns', 'storyboards']
    source_id: UUID


class CreativeDetailFilter(CreativeId):
    item_page: int = Field(default=1, ge=1, le=100)
    text_page: int = Field(default=1, ge=1, le=3)
    preparation_page: int = Field(default=1, ge=1, le=20)


class EmptyInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


@dataclass(frozen=True)
class BusinessServices:
    crews: object
    tasks: object
    resources: object
    plans: object
    availability: object
    creative: object
    changes: object
    call_sheets: object
    locations: object
    scripts: object


def observed(data, kind, label, record_id=None):
    return {'data': data.model_dump(mode='json') if isinstance(data, BaseModel) else data,
            'source': Evidence(kind=kind, label=label, record_id=record_id).model_dump(mode='json')}


def build_tools(services: BusinessServices, user, crew_id, request_id):
    # Every invocation goes through the same authorized service as the page.
    @tool(args_schema=PageInput)
    async def list_members(page=1):
        """查询当前剧组在组成员的总人数、姓名和岗位。total是成员总数，items仅为当前页；人数和名单应使用本工具，不能从档期记录推算。"""
        data = await services.crews.execute(user, 'member.list', request_id,
            crew_id=crew_id, page=page, page_size=10)
        return observed(data, 'members', '当前剧组成员')

    @tool(args_schema=TaskFilter)
    async def list_tasks(page=1, status=None):
        """分页查询当前剧组中本人可见的筹备任务，可按状态过滤。不能据单页推断全量。"""
        data = await services.tasks.execute(user, 'list', request_id, crew_id=crew_id, page=page, page_size=10, status=status)
        payload = data.model_dump(mode='json')
        for item in payload['items']: item.pop('description', None)
        return observed(payload, 'tasks', '筹备任务列表')

    @tool(args_schema=TaskId)
    async def get_task(task_id):
        """读取当前剧组内一项可见任务的说明、状态和当前成果。"""
        data = await services.tasks.execute(user, 'read', request_id, crew_id=crew_id, task_id=task_id)
        return observed(data, 'task', data.task.title, data.task.id)

    @tool(args_schema=PageInput)
    async def list_resources(page=1):
        """分页查看当前剧组的设备、道具、场地目录。登记数量不代表某个时段可用。"""
        data = await services.resources.execute(user, 'list', request_id, crew_id=crew_id, page=page, page_size=10)
        return observed(data, 'resources', '资源目录')

    @tool(args_schema=ResourceId)
    async def get_resource(resource_id):
        """读取当前剧组一项资源的登记状态、数量和预约方式。"""
        data = await services.resources.execute(user, 'get', request_id, crew_id=crew_id, resource_id=resource_id)
        return observed(data, 'resource', data.name, data.id)

    @tool(args_schema=ResourceWindow)
    async def resource_availability(resource_id, range_start, range_end):
        """查询一个不超过31天的带时区整秒区间内资源余量；不创建或确认预约。"""
        window = QueryWindow(range_start=range_start, range_end=range_end)
        data = await services.resources.execute(user, 'availability', request_id, crew_id=crew_id, resource_id=resource_id, window=window)
        return observed(data, 'resource', '资源时段余量', resource_id)

    @tool(args_schema=ReservationFilter)
    async def list_resource_reservations(resource_id, page=1, status=None):
        """查询一项资源中本人可查看的预约记录，可按状态筛选。资源ID来自资源目录；已确认预约不代表实物已经借出。"""
        data = await services.resources.execute(user, 'reservations', request_id, crew_id=crew_id,
            resource_id=resource_id, page=page, page_size=10, status=status)
        payload = data.model_dump(mode='json', include={
            'total': True, 'page': True, 'page_size': True,
            'items': {'__all__': {'id', 'starts_at', 'ends_at', 'quantity', 'status', 'confirmation_mode'}},
        })
        return observed(payload, 'resource_reservations', '资源预约记录', resource_id)

    @tool(args_schema=ResourcePage)
    async def list_resource_checkouts(resource_id, page=1):
        """查询一项设备或道具中本人可见的实物借还记录，包括已还、未还、逾期状态及预计归还时间。可见记录不能代表全组的实物库存。"""
        data = await services.resources.execute(user, 'checkout_list', request_id, crew_id=crew_id,
            resource_id=resource_id, page=page, page_size=10)
        payload = data.model_dump(mode='json', include={
            'total': True, 'page': True, 'page_size': True,
            'items': {'__all__': {'id', 'reservation_id', 'quantity', 'returned_quantity', 'outstanding_quantity',
                'checked_out_at', 'expected_return_at', 'status'}},
        })
        return observed(payload, 'resource_checkouts', '资源实物借还记录', resource_id)

    @tool(args_schema=PageInput)
    async def list_plans(page=1):
        """分页查询本人可见拍摄计划和当前正式版本标识。历史版本不等于当前安排。"""
        data = await services.plans.execute(user, 'read', request_id, crew_id=crew_id, page=page, page_size=10)
        return observed(data, 'plans', '拍摄计划列表')

    @tool(args_schema=VersionId)
    async def get_plan_version(version_id):
        """查看当前剧组可见的一个排期版本，包括场戏、时间、人员及资源；需核对版本是否当前有效。"""
        data = await services.plans.execute(user, 'read', request_id, crew_id=crew_id, version_id=version_id)
        plan = await services.plans.execute(user, 'get_plan', request_id, crew_id=crew_id, plan_id=data.plan_id)
        return observed({'version': data.model_dump(mode='json'), 'plan': plan.model_dump(mode='json')}, 'plan_version', f'{plan.name} · 第{data.version_no}版', data.id)

    @tool(args_schema=EmptyInput)
    async def next_shoot():
        """查询本人可见的下一场正式拍摄安排，含计划和版本ID、北京时间的拍摄日期；没有数据时明确待安排。"""
        data = await services.plans.execute(user, 'next', request_id, crew_id=crew_id)
        if data is None:
            return observed(None, 'plans', '下一次正式拍摄')
        payload = {**data.model_dump(mode='json'),
            'shooting_date': data.starts_at.astimezone(SHANGHAI).date().isoformat()}
        return observed(payload, 'plan_version', f'{data.plan_name} · 第{data.version_no}版', data.version_id)

    @tool(args_schema=SceneScheduleFilter)
    async def find_scene_schedule(keyword, page=1):
        """按场戏编号（如03或3A）或剧本场景关键词（如走廊）查询本人可见的当前正式排期。按时间排序，包含已过去的安排，可能有同名或重复场次。has_more 表示还有下一页。"""
        data = await services.plans.execute(user, 'find_scene_schedule', request_id, crew_id=crew_id,
            keyword=keyword, page=page, page_size=10)
        versions = {item.version_id for item in data.items}
        if len(versions) == 1 and not data.has_more and page == 1:
            item = data.items[0]
            return observed(data, 'plan_version', f'{item.plan_name} · 第{item.version_no}版', item.version_id)
        return observed(data, 'plans', '场戏拍摄安排')

    @tool(args_schema=CallSheetFilter)
    async def list_call_sheets(plan_id, shooting_date=None, page=1):
        """查询本人可见的每日通告目录，可按北京时间拍摄日期筛选。计划ID来自 next_shoot 或 list_plans；目录不代表通告当前有效。"""
        data = await services.call_sheets.execute(user, 'read', request_id,
            crew_id=crew_id, plan_id=plan_id, shooting_date=shooting_date, page=page, page_size=10)
        return observed(data, 'plans', '拍摄计划中的每日通告')

    @tool(args_schema=VersionId)
    async def get_call_sheet(version_id):
        """查询可见的通告版本：集合、联络、注意事项和场次摘要。可用目录中的已发布版本ID；先核对版本有效性，旧稿或待复核版不是当前指令。"""
        data = await services.call_sheets.execute(user, 'read', request_id,
            crew_id=crew_id, version_id=version_id)
        sessions = data.arrangement_snapshot['sessions']
        return observed({
            'shooting_date': data.call_sheet.shooting_date,
            'version_no': data.version_no, 'status': data.status, 'validity_status': data.validity_status,
            'source_current': data.source_current,
            'is_current_published_version': data.id == data.call_sheet.current_published_version_id,
            'gathering_at': data.gathering_at, 'gathering_location': data.gathering_location,
            'contact_note': data.contact_note, 'notes': data.notes,
            'session_total': len(sessions),
            'session_preview': [{key: item[key] for key in ('scene_label', 'starts_at', 'ends_at', 'location_name')}
                for item in sessions[:8]],
            'overnight_continuation_total': len(data.arrangement_snapshot['overnight_continuations']),
        }, 'call_sheet', f'{data.call_sheet.shooting_date} 通告 · 第{data.version_no}版', data.id)

    @tool(args_schema=ResourceId)
    async def get_location_details(resource_id):
        """读取场地地址、进入方式和拍摄限制，以及勘景照片数量；不读取图片。场地资源ID可从资源目录或排期获得。"""
        data = await services.locations.execute(user, 'get', request_id,
            crew_id=crew_id, resource_id=resource_id)
        return observed({'name': data.resource_name, 'status': data.resource_status,
            'details': data.details.model_dump(mode='json'), 'photo_count': len(data.photos)},
            'resource', f'{data.resource_name} · 勘景资料', data.resource_id)

    @tool(args_schema=CalendarWindow)
    async def crew_availability(range_start, range_end, page=1):
        """分页查询有权限查看的剧组档期，范围不超过31天。未登记为未知，不能当作可用。"""
        window = QueryWindow(range_start=range_start, range_end=range_end)
        data = await services.availability.execute(user, 'list', request_id, crew_id=crew_id, window=window, page=page, page_size=10)
        return observed(data, 'availability', '剧组档期')

    @tool(args_schema=PageInput)
    async def list_scripts(page=1):
        """查询当前剧组本人可见的剧本目录和工作版本ID。current_version_id 是当前工作稿，空值表示尚未设置；不读取剧本正文。"""
        data = await services.scripts.execute(user, 'read', request_id, crew_id=crew_id, page=page, page_size=10)
        payload = data.model_dump(mode='json', include={
            'total': True, 'page': True, 'page_size': True,
            'items': {'__all__': {'id', 'title', 'current_version_id'}},
        })
        return observed(payload, 'scripts', '剧本目录')

    @tool(args_schema=CreativeFilter)
    async def list_creative_versions(kind, source_id, page=1):
        """分页查场戏拆解或分镜版本。breakdowns 的 source_id 是剧本版本ID，来自 list_scripts；storyboards 的 source_id 是场戏修订ID，来自拆解正文 items.id。版本按新到旧排列，最新草稿不代表已确认。"""
        data = await services.creative.execute(user, 'read', request_id,
            crew_id=crew_id, kind=kind, source_id=source_id, page=page, page_size=10)
        return observed(data, 'scripts', '场戏拆解版本目录' if kind == 'breakdowns' else '分镜版本目录')

    @tool(args_schema=CreativeSceneFilter)
    async def find_creative_scenes(keyword, script_id=None, page=1):
        """按编号（03或3A）或场景关键词（走廊）找创作场戏。仅查询各剧本当前工作稿的最新已确认拆解，可选剧本ID。同名匹配需区分剧本和场号。返回scene_revision_id可查分镜目录，breakdown_id可读拆解。未匹配时说明查询范围。"""
        data = await services.creative.execute(user, 'find_scenes', request_id,
            crew_id=crew_id, kind='breakdowns', keyword=keyword, script_id=script_id, page=page, page_size=10)
        return observed(data, 'scripts', '当前工作稿的已确认场戏')

    @tool(args_schema=CreativeDetailFilter)
    async def get_creative_draft(kind, object_id, item_page=1, text_page=1, preparation_page=1):
        """分条读取拆解或文字分镜，每个item_page一场或一镜。item_total是条目总数。长备注、画面及声音每个text_page最多800字符，text_page_count是页数。人物及资源需求每个preparation_page各5条，均有总数和下一页标记。不能把单页当作完整稿件；草稿需人工确认。"""
        data = await services.creative.execute(user, 'read', request_id, crew_id=crew_id, kind=kind, object_id=object_id)
        payload = data.model_dump(mode='json', exclude={'items'})
        payload.update(item_total=len(data.items), item_page=item_page, has_more=item_page < len(data.items), items=[])
        for original in data.items[item_page - 1:item_page]:
            item = original.copy()
            text_lengths = [len(item.get(field) or '') for field in ('production_note', 'visual_content', 'dialogue_sound')]
            item.update(text_page=text_page, text_page_count=max(1, (max(text_lengths) + 799) // 800))
            for field in ('production_note', 'visual_content', 'dialogue_sound'):
                if isinstance(item.get(field), str):
                    item[field] = item[field][(text_page - 1) * 800:text_page * 800]
            if kind == 'breakdowns':
                item['preparation_page'] = preparation_page
                for field in ('characters', 'resource_needs'):
                    values = original.get(field, [])
                    item[field + '_total'] = len(values)
                    item[field + '_has_more'] = preparation_page * 5 < len(values)
                    item[field] = values[(preparation_page - 1) * 5:preparation_page * 5]
            payload['items'].append(item)
        return observed(payload, 'breakdown' if kind == 'breakdowns' else 'storyboard',
            f'{"场戏拆解" if kind == "breakdowns" else "文字分镜"} · 第{data.version_no}版', object_id)

    @tool(args_schema=CreativeId)
    async def get_creative_source_status(kind, object_id):
        """核对拆解或分镜与当前剧本工作稿的关系。稿件已确认仍可能来源过时；需区分待复核、仍适用、需要修订及未设置工作稿。"""
        data = await services.creative.execute(user, 'source_assessment', request_id,
            crew_id=crew_id, kind=kind, object_id=object_id)
        return observed(data, 'breakdown' if kind == 'breakdowns' else 'storyboard', '创作资料来源状态', object_id)

    @tool(args_schema=ChangeFilter)
    async def list_preparation_issues(category, page=1):
        """只读查询场戏、分镜、排期或通告因已录入信息变化而需要复核的事项，不是全面筹备验收。"""
        data = await services.changes.list(user, crew_id, request_id, category=category, page=page, page_size=10)
        return observed(data, 'changes', '需要重新确认的安排')

    return [list_tasks, get_task, list_resources, get_resource, resource_availability,
            list_plans, get_plan_version, next_shoot, find_scene_schedule, crew_availability, get_creative_draft,
            list_preparation_issues, list_members, list_call_sheets, get_call_sheet, get_location_details,
            list_resource_reservations, list_resource_checkouts,
            list_scripts, list_creative_versions, get_creative_source_status, find_creative_scenes]
