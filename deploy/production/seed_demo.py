"""Create a fresh synthetic filming scenario for the cloud demonstration."""

import asyncio

from datetime import UTC, datetime, time, timedelta

import json

import os

from pathlib import Path

from secrets import token_urlsafe

import subprocess

import sys

from uuid import uuid4

from zoneinfo import ZoneInfo

from alembic import command

from alembic.config import Config

from pydantic import SecretStr

from sqlalchemy import insert, select, text

from sqlalchemy.engine import make_url

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from silencio_set.accounts.models import User

from silencio_set.accounts.passwords import PasswordService

from silencio_set.core import config as config_module

from silencio_set.crews.models import CrewMember, MemberRole

from silencio_set.crews.schemas import CrewCreate, MemberRolesUpdate

from silencio_set.creative.schemas import Source, SceneSave, ShotSave

from silencio_set.creative.casting_schemas import CastingSave

from silencio_set.scripts.schemas import ScriptCreate, ScriptText, WorkingVersion

from silencio_set.tasks.schemas import TaskCreate, SubmissionInput, VersionInput

from silencio_set.resources.schemas import ResourceCreate, ReservationCreate

from silencio_set.resources.stock import StockCreate

from silencio_set.locations.schemas import LocationDetailsEdit

from silencio_set.availability.schemas import QueryWindow, ReplaceAvailability

from silencio_set.plans.schemas import PlanCreate, VersionCreate, SessionsSave, PublishInput

from silencio_set.call_sheets.schemas import CallSheetCreate, CallSheetEdit, CallSheetPublish

from silencio_set.notifications.repository import NotificationConsumer

from silencio_set.main import create_app

LOCAL=Path('/app/storage/cloud-demo')

LOCAL.mkdir(parents=True, exist_ok=True)

BLOCKS=[
'''01｜教学楼三层走廊｜傍晚｜内
周禾抱着装有旧磁带的纸箱，停在广播室门前。
陈屿从楼梯口追来，递给她一把钥匙。
陈屿：今晚七点，他们就要拆掉这间屋子。
周禾：那我们还有时间，把最后一句话说完。
走廊尽头的日光逐渐变暗。两人推门进入广播室。''',
'''02｜校园广播室｜夜｜内
桌上只有一盏台灯。周禾将没有标签的磁带放进录音机。
磁带里传来两年前新生报到时的校园广播，随后是一段未播出的留言。
录音：如果以后有人听到，希望你还记得第一次来到这里的样子。
周禾摘下耳机，看着已经空掉的值班表。
周禾：这段留言，一直没有人播过。
陈屿在门口示意，停电前只剩最后一小时。''',
'''03｜校园广播室｜夜｜内
周禾按下话筒开关。陈屿在玻璃另一侧看着电平表。
周禾：这里是校园广播站，今晚的最后一次播音。
她停顿片刻，按下磁带播放键。
旧留言与当下的声音交错。陈屿关掉走廊的灯，只留下台灯。
周禾：信号会结束，但我们听到过的声音不会。
电平表缓缓归零。两人收好磁带，离开房间。'''
]

SCRIPT='\n\n'.join(BLOCKS)

async def seed(settings, rows):
    engine=create_async_engine(settings.database_url.get_secret_value(),hide_parameters=True)
    try:
        async with engine.begin() as connection: await connection.execute(insert(User.__table__),rows)
    finally: await engine.dispose()
    app=create_app(settings)
    async with app.router.lifespan_context(app):
        state=app.state
        sessions=state.auth.repository.sessions
        async with sessions() as session:
            director=await session.scalar(select(User).where(User.email_normalized=='director@example.com'))
        assert director is not None and director.profile_completed
        rid=uuid4().hex
        crew=await state.crews.execute(director,'crew.create',rid,body=CrewCreate(
            name='末班信号学生剧组',project_name='末班信号',
            description='虚构演示案例｜8分钟校园剧情短片。毕业前夜，广播站停播前的最后一次播音。'))
        crew_id=crew.id
        await state.crews.execute(director,'member.roles.replace',rid,crew_id=crew_id,member_id=crew.membership.id,
            body=MemberRolesUpdate(expected_lock_version=1,role_codes=['admin','director','producer','writer']))
        users={'director':director}
        members={'director':crew.membership.id}
        epochs={}
        account_password=token_urlsafe(16)
        profiles=[('producer','陈映',['producer']),('camera','许照',['cinematographer']),
            ('sound','宋音',['staff']),('art','林夏',['art']),('actor_a','周禾',['actor']),('actor_b','陈屿',['actor'])]
        async with sessions() as session, session.begin():
            for code,name,roles in profiles:
                email=f'demo.{code}.{crew_id.hex[:6]}@example.com'
                now=datetime.now(UTC)
                user=User(email=email,email_normalized=email,password_hash=PasswordService().hash(account_password),
                    display_name=name,profile_completed_at=now,email_verified_at=now,status='active',lock_version=1)
                session.add(user); await session.flush()
                member=CrewMember(crew_id=crew_id,user_id=user.id,display_name=name,status='active',lock_version=1)
                session.add(member); await session.flush()
                for role in roles: session.add(MemberRole(crew_id=crew_id,member_id=member.id,role_code=role))
                users[code],members[code]=user,member.id
            for code,member_id in members.items():
                member=await session.get(CrewMember,member_id)
                epochs[code]=member.joined_at
        day=datetime.now(ZoneInfo('Asia/Shanghai')).date()+timedelta(days=1)
        def at(hour,minute=0): return datetime.combine(day,time(hour,minute),ZoneInfo('Asia/Shanghai'))
        window=QueryWindow(range_start=at(14),range_end=at(20))
        for code,user in users.items():
            calendar=await state.availability.execute(user,'own',rid,crew_id=crew_id,window=window)
            await state.availability.execute(user,'replace',rid,crew_id=crew_id,body=ReplaceAvailability(
                **window.model_dump(),expected_lock_version=calendar.lock_version,
                expected_membership_joined_at=calendar.membership_joined_at,
                intervals=[{'starts_at':at(14),'ends_at':at(20),'availability':'available'}]))
        resources={}
        definitions=[('camera','Sony A7 IV 摄影机','equipment',1,'台','学院借用，含一块主电池；拍摄前检查存储卡。'),
            ('tripod','液压三脚架','equipment',1,'套','与摄影机配套使用，转场前收紧锁扣。'),
            ('light','LED柔光灯','equipment',2,'盏','室内夜戏用一盏主灯，另一盏作备用。'),
            ('recorder','便携录音机','equipment',1,'台','拍摄前做底噪测试，关闭自动增益。'),
            ('mic','枪式麦克风及挑杆','equipment',1,'套','录音机配套设备，注意避开镜头上沿。'),
            ('tape','旧磁带与便携磁带机','prop',1,'套','关键叙事道具，磁带标签保持一致。'),
            ('hall','南区教学楼三层走廊','location',1,'处','勘景已确认：保留消防通道，避开课间人流。'),
            ('radio','校园广播室','location',1,'间','勘景已确认：可用插座两处，空调须在正式收音时关闭。')]
        for code,name,kind,quantity,unit,note in definitions:
            resources[code]=await state.resources.execute(director,'create',rid,crew_id=crew_id,
                body=ResourceCreate(name=name,resource_type=kind,unit=unit,total_quantity=quantity,
                    manager_member_id=members['producer'],approval_policy='automatic',description=note),idempotency_key=str(uuid4()))
        for code,address,access,constraint in [
            ('hall','南区教学楼B座三层东侧','15:00由制片统一带队入场。','不得封堵消防门；教学期间保持安静，离场恢复原状。'),
            ('radio','学生活动中心二层广播站','钥匙由制片领取，19:30前归还。','总负载不超过现有插座额定功率；收音时关闭空调，窗户做遮光处理。')]:
            await state.locations.execute(director,'edit_details',rid,crew_id=crew_id,resource_id=resources[code].id,
                body=LocationDetailsEdit(expected_lock_version=1,address=address,access_instructions=access,shooting_constraints=constraint),
                idempotency_key=str(uuid4()))
        stock=await state.resources.execute(director,'stock_create',rid,crew_id=crew_id,body=StockCreate(
            name='AA充电电池',unit='节',initial_quantity=12,manager_member_id=members['producer'],description='录音机及备用设备电池，拍摄前统一充满。'),idempotency_key=str(uuid4()))
        bookings={}
        for code,resource in resources.items():
            bookings[code]=await state.resources.execute(users['producer'],'apply',rid,crew_id=crew_id,
                body=ReservationCreate(resource_id=resource.id,starts_at=at(15),ends_at=at(19,30),quantity=1),idempotency_key=str(uuid4()))
        script=await state.scripts.execute(director,'create',rid,crew_id=crew_id,
            body=ScriptCreate(title='《末班信号》拍摄剧本'),idempotency_key=str(uuid4()))
        added=await state.scripts.execute(director,'add_version',rid,crew_id=crew_id,script_id=script.script.id,
            body=ScriptText(expected_lock_version=script.script.lock_version,text=SCRIPT),idempotency_key=str(uuid4()))
        version=added.version
        await state.scripts.execute(director,'confirm',rid,crew_id=crew_id,script_id=script.script.id,version_id=version.id,
            body=VersionInput(expected_lock_version=version.lock_version),idempotency_key=str(uuid4()))
        await state.scripts.execute(director,'set_working',rid,crew_id=crew_id,script_id=script.script.id,
            body=WorkingVersion(expected_lock_version=added.script.lock_version,version_id=version.id),idempotency_key=str(uuid4()))
        breakdown=await state.creative.execute(director,'create',rid,crew_id=crew_id,kind='breakdowns',body=Source(source_id=version.id),idempotency_key=str(uuid4()))
        scene_data=[]; line=1
        for index,block in enumerate(BLOCKS):
            location='hall' if index==0 else 'radio'
            needs=[{'resource_type':resources[key].resource_type,'name':resources[key].name,'quantity':1,
                'unit':resources[key].unit,'resource_id':resources[key].id} for key in ['camera','mic',location]]
            scene_data.append({'scene_number':f'{index+1:02d}','location_text':resources[location].name,
                'time_of_day':'other' if index==0 else 'night','source_start':index+1,'source_end':index+1,
                'production_note':['走廊利用傍晚自然光，先拍有日光的镜头。','夜戏遮光后拍摄；记录30秒环境底噪。','保持台灯、磁带标签与上一场连续，19:00前完成。'][index],
                'characters':[{'name':'周禾'},{'name':'陈屿'}], 'resource_needs':needs})
            line+=len(block.splitlines())+1
        breakdown=await state.creative.execute(director,'save',rid,crew_id=crew_id,kind='breakdowns',object_id=breakdown.id,
            body=SceneSave(expected_lock_version=breakdown.lock_version,scenes=scene_data),idempotency_key=str(uuid4()))
        breakdown=await state.creative.execute(director,'confirm',rid,crew_id=crew_id,kind='breakdowns',object_id=breakdown.id,
            body=VersionInput(expected_lock_version=breakdown.lock_version),idempotency_key=str(uuid4()))
        scenes=sorted(breakdown.items,key=lambda item:item['scene_number'])
        shot_sets=[
            [('全景','周禾抱纸箱停在走廊尽头，广播室门牌进入画面。','固定','远处下课铃，渐弱。'),
             ('中景','陈屿从楼梯口追来，递出钥匙。','轻微跟移','陈屿：今晚七点，他们就要拆掉这间屋子。'),
             ('特写','周禾握住钥匙，转向广播室的门锁。','固定','周禾：那我们还有时间，把最后一句话说完。')],
            [('全景','广播室台灯亮着，两人放下纸箱。','固定','门合上，走廊声音被隔开。'),
             ('特写','磁带进入录音机，播放键被按下。','固定','磁带机机械声。'),
             ('近景','周禾戴耳机倾听旧留言。','缓慢推近','旧录音：希望你还记得第一次来到这里的样子。'),
             ('特写','空白值班表与周禾摘下的耳机。','固定','周禾：这段留言，一直没有人播过。')],
            [('近景','周禾按下话筒开关，电平表开始跳动。','固定','周禾：这里是校园广播站，今晚的最后一次播音。'),
             ('中景','玻璃另一侧的陈屿注视周禾，抬手示意继续。','固定','旧留言与现场声音交错。'),
             ('全景','台灯熄灭，两人收好磁带离开，广播室归于安静。','固定','周禾：信号会结束，但我们听到过的声音不会。')]]
        for index,scene in enumerate(scenes):
            board=await state.creative.execute(director,'create',rid,crew_id=crew_id,kind='storyboards',body=Source(source_id=scene['id']),idempotency_key=str(uuid4()))
            board=await state.creative.execute(director,'save',rid,crew_id=crew_id,kind='storyboards',object_id=board.id,
                body=ShotSave(expected_lock_version=board.lock_version,shots=[{'shot_number':f'{index+1:02d}-{j+1:02d}',
                    'shot_size':size,'visual_content':visual,'camera_movement':move,'dialogue_sound':sound,'duration_seconds':12}
                    for j,(size,visual,move,sound) in enumerate(shot_sets[index])]),idempotency_key=str(uuid4()))
            await state.creative.execute(director,'confirm',rid,crew_id=crew_id,kind='storyboards',object_id=board.id,
                body=VersionInput(expected_lock_version=board.lock_version),idempotency_key=str(uuid4()))
        for character,code in [('周禾','actor_a'),('陈屿','actor_b')]:
            casting=await state.creative.execute(director,'read',rid,crew_id=crew_id,kind='casting',object_id=script.script.id,page=1)
            await state.creative.execute(director,'save',rid,crew_id=crew_id,kind='casting',object_id=script.script.id,
                body=CastingSave(expected_lock_version=casting.lock_version,character_name=character,member_id=members[code],membership_joined_at=epochs[code]),idempotency_key=str(uuid4()))
        task_rows=[]
        tasks=[('确认广播室钥匙及用电许可','producer','completed',12,'已与场地管理方确认，19:30前归还钥匙。'),
            ('完成第一场对白排练','actor_a','completed',13,'对白节奏以自然交谈为准，走廊走位已对齐。'),
            ('完成广播室灯光试摆','camera','pending',14,'主灯用柔光；控制试摆时间，避免为单个镜头拖延整日拍摄。'),
            ('录制广播室环境底噪样本','sound','in_progress',14,'分别记录空调开关两种环境声，检查录音机增益及麦克风线材。'),
            ('检查磁带道具与台词页','art','pending',14,'保持磁带标签一致，打印两套台词页并放入道具箱。'),
            ('验收试录音频与对白清晰度','sound','pending_review',15,'重要交付：请导演试听后确认，避免现场才发现底噪问题。'),
            ('确认演员服装连续性','actor_b','pending',14,'深色外套不更换；提前拍摄服装参考照片供现场对照。')]
        for title,code,status,hour,note in tasks:
            task=await state.tasks.execute(director,'create',rid,crew_id=crew_id,body=TaskCreate(title=title,description=note,
                owner_member_id=members[code],due_at=at(hour),requires_review=status=='pending_review',
                reviewer_member_id=members['director'] if status=='pending_review' else None),idempotency_key=str(uuid4()))
            if status=='in_progress':
                task=await state.tasks.execute(users[code],'start',rid,crew_id=crew_id,task_id=task.id,body=VersionInput(expected_lock_version=task.lock_version))
            elif status in {'completed','pending_review'}:
                if status=='pending_review':
                    task=await state.tasks.execute(users[code],'start',rid,crew_id=crew_id,task_id=task.id,
                        body=VersionInput(expected_lock_version=task.lock_version))
                task=await state.tasks.execute(users[code],'submit',rid,crew_id=crew_id,task_id=task.id,
                    body=SubmissionInput(expected_lock_version=task.lock_version,completion_note=note),idempotency_key=str(uuid4()))
            task_rows.append({'title':title,'status':task.status})
        plan=await state.plans.execute(director,'create',rid,crew_id=crew_id,body=PlanCreate(name='第一拍摄日 · 走廊与广播室'),idempotency_key=str(uuid4()))
        plan_version=await state.plans.execute(director,'version',rid,crew_id=crew_id,object_id=plan.id,body=VersionCreate(),idempotency_key=str(uuid4()))
        session_data=[]
        for index,(start,end) in enumerate([(at(16),at(16,45)),(at(17),at(18)),(at(18,15),at(19))]):
            location='hall' if index==0 else 'radio'
            keys=['camera','tripod','light','recorder','mic']+(['tape'] if index else [])
            session_data.append({'scene_revision_id':scenes[index]['id'],'starts_at':start,'ends_at':end,
                'location_resource_id':resources[location].id,'location_reservation_id':bookings[location].id,
                'transition_minutes':0 if index==0 else 15,'note':scene_data[index]['production_note'],
                'members':[{'member_id':member_id,'membership_joined_at':epochs[code]} for code,member_id in members.items()],
                'resources':[{'resource_id':resources[key].id,'reservation_id':bookings[key].id,'quantity':1} for key in keys]})
        plan_version=await state.plans.execute(director,'save',rid,crew_id=crew_id,object_id=plan_version.id,
            body=SessionsSave(expected_lock_version=plan_version.lock_version,sessions=session_data),idempotency_key=str(uuid4()))
        proof=await state.plans.execute(director,'preflight',rid,crew_id=crew_id,version_id=plan_version.id,body=VersionInput(expected_lock_version=plan_version.lock_version))
        assert not proof.blockers, [item.code for item in proof.blockers]
        await state.plans.execute(director,'publish',rid,crew_id=crew_id,version_id=plan_version.id,
            body=PublishInput(expected_lock_version=proof.checked_lock_version,checked_data_revision=proof.checked_data_revision,
                expected_current_published_version_id=proof.expected_current_published_version_id,
                confirmed_unknown_item_ids=[item.item_id for item in proof.unknown_items]),idempotency_key=str(uuid4()))
        sheet=await state.call_sheets.execute(director,'create',rid,crew_id=crew_id,
            body=CallSheetCreate(source_plan_version_id=plan_version.id,shooting_date=day),idempotency_key=str(uuid4()))
        sheet=await state.call_sheets.execute(director,'edit',rid,crew_id=crew_id,target_id=sheet.id,
            body=CallSheetEdit(expected_lock_version=sheet.lock_version,gathering_at=at(15),gathering_location='学生活动中心二层广播室门口',
                contact_note='现场协调：制片陈映。请通过剧组成员页联系。',notes='15:00集合检查设备；15:30走位；16:00开拍；19:00收工；19:30前归还钥匙。正式收音关闭空调，消防通道保持畅通。'),idempotency_key=str(uuid4()))
        sheet=await state.call_sheets.execute(director,'publish',rid,crew_id=crew_id,target_id=sheet.id,
            body=CallSheetPublish(expected_lock_version=sheet.lock_version,expected_current_published_version_id=None),idempotency_key=str(uuid4()))
        draft=await state.plans.execute(director,'version',rid,crew_id=crew_id,object_id=plan.id,
            body=VersionCreate(copy_from=plan_version.id),idempotency_key=str(uuid4()))
        conflicting=[dict(item) for item in session_data]
        conflicting[1]={**conflicting[1],'starts_at':at(16,30),'ends_at':at(17,30),
            'note':'演示用冲突草稿：第二场提前到16:30，与第一场的人员及器材占用重叠。尚未发布。'}
        draft=await state.plans.execute(director,'save',rid,crew_id=crew_id,object_id=draft.id,
            body=SessionsSave(expected_lock_version=draft.lock_version,sessions=conflicting),idempotency_key=str(uuid4()))
        bad=await state.plans.execute(director,'preflight',rid,crew_id=crew_id,version_id=draft.id,body=VersionInput(expected_lock_version=draft.lock_version))
        assert bad.blockers, 'The conflict demonstration must be detectable'
        consumer=NotificationConsumer(sessions)
        while await consumer.consume_once(): pass
        assert (await state.plans.execute(director,'next',rid,crew_id=crew_id)).starts_at==at(16)
        async with sessions() as session:
            counts={name:(await session.execute(text(f'SELECT count(*) FROM {name}'))).scalar_one() for name in [
                'crews','crew_members','tasks','resources','resource_reservations','diane_conversations','diane_task_proposals']}
        assert counts['crews']==1 and counts['diane_conversations']==0 and counts['diane_task_proposals']==0
        report={'database':make_url(settings.database_url.get_secret_value()).database,'crew_id':str(crew_id),
            'crew_name':crew.name,'project_name':crew.project_name,'shooting_date':day.isoformat(),'counts':counts,
            'scene_count':3,'shot_count':10,'published_plan_version_id':str(plan_version.id),'conflict_draft_id':str(draft.id),
            'call_sheet_version_id':str(sheet.id),'conflict_codes':sorted(set(item.code for item in bad.blockers)),
            'tasks':task_rows,'primary_email':director.email,'accounts_preserved':len(rows),'model_requests':0}
        (LOCAL/'demo-case-private-accounts.json').write_text(json.dumps({'password':account_password,
            'accounts':[{ 'name':user.display_name,'email':user.email,'role':code} for code,user in users.items() if code!='director']},ensure_ascii=False),encoding='utf-8')
        return report

async def main():
    from silencio_set.core.config import Settings
    from silencio_set.accounts.passwords import validate_new_password
    settings=Settings()
    engine=create_async_engine(settings.database_url.get_secret_value(),hide_parameters=True)
    try:
        async with engine.connect() as connection:
            if (await connection.execute(text('SELECT count(*) FROM users'))).scalar_one():
                raise SystemExit('Demo seeding requires a fresh database; no data changed.')
    finally: await engine.dispose()
    now=datetime.now(UTC)
    password=validate_new_password(os.environ['BOOTSTRAP_PASSWORD'])
    rows=[dict(id=uuid4(),email='director@example.com',email_normalized='director@example.com',
        password_hash=PasswordService().hash(password),display_name='导演同学',profile_completed_at=now,
        email_verified_at=now,status='active',lock_version=1)]
    report=await seed(settings,rows)
    (LOCAL/'cloud-demo-ready.json').write_text(json.dumps(report,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({'crew':report['crew_name'],'members':report['counts']['crew_members'],
        'scenes':report['scene_count'],'shots':report['shot_count'],'shooting_date':report['shooting_date'],
        'model_requests':report['model_requests']},ensure_ascii=False))

if __name__=='__main__': asyncio.run(main())
