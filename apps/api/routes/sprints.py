"""迭代（Sprint）与看板相关 API。"""

from datetime import datetime

from flask import Blueprint, request, jsonify
from flask_login import current_user, login_required

from extensions import db
from models import (
    Project, Sprint, Issue, Requirement, Bug,
    SprintWorkLog, WorkLog, organization_members,
)
from routes.input_utils import parse_nullable_int, parse_int, parse_float, parse_date, parse_worklog_date
from routes.item_codes import generate_sprint_code_prefix

bp = Blueprint('sprints', __name__, url_prefix='/api')


def _check_project_access(project):
    org = project.organization
    is_owner = org.owner_id == current_user.id
    is_member = db.session.query(organization_members).filter_by(
        user_id=current_user.id, organization_id=org.id
    ).first() is not None
    return is_owner or is_member


def _check_org_admin(org):
    if org.owner_id == current_user.id:
        return True
    return db.session.query(organization_members).filter_by(
        user_id=current_user.id,
        organization_id=org.id,
        role='admin',
    ).first() is not None


def _parse_sprint_deadlines(data, existing=None):
    deadlines = {}
    for field in ('development_deadline', 'testing_deadline'):
        if field in data:
            value = data[field]
            if value is not None and not isinstance(value, str):
                raise ValueError(f'{field} 日期格式错误，请使用 YYYY-MM-DD')
            deadlines[field] = parse_date(value, field)
    merged = {**(existing or {}), **deadlines}
    development = merged.get('development_deadline')
    testing = merged.get('testing_deadline')
    if development and testing and development > testing:
        raise ValueError('研发截止日期不能晚于测试截止日期')
    return deadlines


@bp.route('/projects/<int:project_id>/sprints', methods=['POST'])
@login_required
def create_sprint(project_id):
    data = request.get_json()
    project = Project.query.get_or_404(project_id)
    if not _check_project_access(project):
        return jsonify({'error': '无权访问'}), 403
    if not isinstance(data, dict):
        return jsonify({'error': '请求数据无效'}), 400
    try:
        start_date = parse_date(data.get('start_date'), 'start_date', required=True)
        end_date = parse_date(data.get('end_date'), 'end_date', required=True)
        deadlines = _parse_sprint_deadlines(data)
        owner_id = parse_nullable_int(data.get('owner_id'), 'owner_id') or current_user.id
    except (ValueError, TypeError) as exc:
        return jsonify({'error': str(exc)}), 400
    try:
        code_prefix = generate_sprint_code_prefix()
    except RuntimeError as exc:
        return jsonify({'error': str(exc)}), 503
    sprint = Sprint(
        name=data['name'],
        start_date=start_date,
        end_date=end_date,
        project_id=project_id,
        description=data.get('description'),
        goal=data.get('goal'),
        category=data.get('category'),
        owner_id=owner_id,
        code_prefix=code_prefix,
        next_item_number=1,
        **deadlines,
    )
    db.session.add(sprint)
    db.session.commit()
    return jsonify({'sprint': sprint.to_dict()}), 201


@bp.route('/sprints/<int:sprint_id>', methods=['GET'])
@login_required
def get_sprint(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    if not _check_project_access(sprint.project):
        return jsonify({'error': '无权访问'}), 403
    logs = sprint.work_logs.order_by(SprintWorkLog.date.desc(), SprintWorkLog.created_at.desc()).all()
    return jsonify({
        'sprint': sprint.to_dict(),
        'work_logs': [l.to_dict() for l in logs],
        'can_delete': _check_org_admin(sprint.project.organization),
    })


@bp.route('/sprints/<int:sprint_id>', methods=['PUT'])
@login_required
def update_sprint(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    if not _check_project_access(sprint.project):
        return jsonify({'error': '无权访问'}), 403
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify({'error': '请求数据无效'}), 400
    existing = {
        'development_deadline': sprint.development_deadline,
        'testing_deadline': sprint.testing_deadline,
    }
    updates = {field: data[field] for field in ('name', 'status', 'description', 'goal', 'category') if field in data}
    try:
        deadlines = _parse_sprint_deadlines(data, existing) if existing.keys() & data.keys() else {}
        if 'owner_id' in data:
            updates['owner_id'] = parse_nullable_int(data['owner_id'], 'owner_id')
        for field in ('start_date', 'end_date'):
            if field in data:
                updates[field] = parse_date(data[field], field)
    except (ValueError, TypeError) as exc:
        return jsonify({'error': str(exc)}), 400
    if deadlines:
        matched = Sprint.query.filter_by(id=sprint_id, **existing).update(
            {**updates, **deadlines}, synchronize_session=False,
        )
        if not matched:
            db.session.rollback()
            return jsonify({'error': '截止日期已被其他人修改，请重新加载后再保存'}), 409
    else:
        for field, value in updates.items():
            setattr(sprint, field, value)
    db.session.commit()
    return jsonify(sprint.to_dict())


@bp.route('/sprints/<int:sprint_id>', methods=['DELETE'])
@login_required
def delete_sprint(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    if not _check_org_admin(sprint.project.organization):
        return jsonify({'error': '无权删除迭代'}), 403

    project_id = sprint.project_id
    issue_ids = [row[0] for row in db.session.query(Issue.id).filter_by(sprint_id=sprint.id)]
    try:
        if issue_ids:
            WorkLog.query.filter(WorkLog.issue_id.in_(issue_ids)).delete(synchronize_session=False)
            Issue.query.filter(Issue.id.in_(issue_ids)).delete(synchronize_session=False)
        Requirement.query.filter_by(sprint_id=sprint.id).update(
            {'sprint_id': None}, synchronize_session=False
        )
        Bug.query.filter_by(sprint_id=sprint.id).update(
            {'sprint_id': None}, synchronize_session=False
        )
        SprintWorkLog.query.filter_by(sprint_id=sprint.id).delete(synchronize_session=False)
        db.session.delete(sprint)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({'error': '删除迭代失败，请重试'}), 500

    return jsonify({'success': True, 'project_id': project_id})


@bp.route('/sprints/<int:sprint_id>/worklogs', methods=['POST'])
@login_required
def add_sprint_worklog(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    if not _check_project_access(sprint.project):
        return jsonify({'error': '无权访问'}), 403
    data = request.get_json()
    try:
        log_date = parse_worklog_date(data.get('date'))
        hours = parse_float(data.get('hours'), 'hours')
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    log = SprintWorkLog(
        sprint_id=sprint.id,
        user_id=current_user.id,
        date=log_date,
        hours=hours,
        description=data.get('description', '')
    )
    db.session.add(log)
    db.session.commit()
    return jsonify({'log': log.to_dict(), 'sprint': sprint.to_dict()}), 201


@bp.route('/sprints/<int:sprint_id>/requirements', methods=['PUT'])
@login_required
def update_sprint_requirements(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    if not _check_project_access(sprint.project):
        return jsonify({'error': '无权访问'}), 403
    data = request.get_json(silent=True) or {}
    raw_requirement_ids = data.get('requirement_ids', [])
    if not isinstance(raw_requirement_ids, list):
        return jsonify({'error': 'requirement_ids 必须是数组'}), 400
    delete_unbound_tasks = data.get('delete_unbound_tasks', False)
    if not isinstance(delete_unbound_tasks, bool):
        return jsonify({'error': 'delete_unbound_tasks 必须是布尔值'}), 400
    try:
        requirement_ids = {
            parse_int(req_id, 'requirement_id') for req_id in raw_requirement_ids
        }
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400

    selected_requirements = []
    if requirement_ids:
        selected_requirements = Requirement.query.filter(
            Requirement.id.in_(requirement_ids)
        ).all()
        if len(selected_requirements) != len(requirement_ids):
            return jsonify({'error': '部分需求不存在'}), 400
        if any(requirement.project_id != sprint.project_id for requirement in selected_requirements):
            return jsonify({'error': '部分需求不属于当前项目'}), 400
        occupied = [
            requirement for requirement in selected_requirements
            if requirement.sprint_id not in (None, sprint.id)
        ]
        if occupied:
            return jsonify({'error': '部分需求已被其他迭代绑定，请重新选择'}), 409

    current_requirement_ids = {
        requirement.id for requirement in Requirement.query.filter_by(sprint_id=sprint_id).all()
    }
    removed_requirement_ids = current_requirement_ids - requirement_ids
    deleted_issue_count = 0
    if delete_unbound_tasks and removed_requirement_ids:
        issue_ids = [
            issue_id for (issue_id,) in db.session.query(Issue.id).filter(
                Issue.sprint_id == sprint_id,
                Issue.requirement_id.in_(removed_requirement_ids),
            ).all()
        ]
        if issue_ids:
            WorkLog.query.filter(WorkLog.issue_id.in_(issue_ids)).delete(synchronize_session=False)
            deleted_issue_count = Issue.query.filter(Issue.id.in_(issue_ids)).delete(
                synchronize_session=False
            )

    Requirement.query.filter_by(sprint_id=sprint_id).update(
        {'sprint_id': None}, synchronize_session=False
    )
    if requirement_ids:
        Requirement.query.filter(Requirement.id.in_(requirement_ids)).update(
            {'sprint_id': sprint_id, 'status': 'in_progress'}, synchronize_session=False
        )
    db.session.commit()
    requirements = Requirement.query.filter_by(sprint_id=sprint_id).all()
    return jsonify({
        'sprint': sprint.to_dict(),
        'requirements': [r.to_dict() for r in requirements],
        'deleted_issue_count': deleted_issue_count,
    })


@bp.route('/sprints/<int:sprint_id>/requirements', methods=['GET'])
@login_required
def get_sprint_requirements(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    requirements = Requirement.query.filter_by(sprint_id=sprint_id).order_by(Requirement.priority).all()
    return jsonify({'requirements': [r.to_dict() for r in requirements]})


@bp.route('/projects/<int:project_id>/board', methods=['GET'])
@login_required
def get_board(project_id):
    project = Project.query.get_or_404(project_id)
    if not _check_project_access(project):
        return jsonify({'error': '无权访问'}), 403
    sprint_id = request.args.get('sprint_id', type=int)
    if sprint_id:
        target_sprint = Sprint.query.filter_by(id=sprint_id, project_id=project_id).first()
    else:
        target_sprint = project.sprints.filter_by(status='active').first()
    if not target_sprint:
        return jsonify({
            'error': '没有活跃的迭代',
            'has_sprint': False,
            'project': project.to_dict(),
            'organization': project.organization.to_dict()
        })
    requirements = Requirement.query.filter_by(sprint_id=target_sprint.id).order_by(Requirement.priority).all()
    all_issues = target_sprint.issues.all()
    all_bugs = Bug.query.filter(
        (Bug.sprint_id == target_sprint.id) | (Bug.requirement_id.in_([r.id for r in requirements]))
    ).filter_by(project_id=project_id).all()

    def issue_to_board_item(issue):
        d = issue.to_dict()
        d['item_type'] = 'task'
        return d

    def bug_to_board_item(bug):
        d = bug.to_dict()
        d['item_type'] = 'bug'
        status_map = {
            'open': 'todo',
            'in_progress': 'doing',
            'fixed': 'doing',
            'resolved': 'doing',  # historical value before “已解决” was renamed
            'closed': 'done',
            'rejected': 'done'
        }
        d['board_status'] = status_map.get(bug.status, 'todo')
        return d

    swimlanes = []
    for req in requirements:
        req_issues = [issue_to_board_item(i) for i in all_issues if i.requirement_id == req.id]
        req_bugs = [bug_to_board_item(b) for b in all_bugs if b.requirement_id == req.id]
        all_items = req_issues + req_bugs
        swimlanes.append({
            'requirement': req.to_dict(),
            'todo': [item for item in all_items if (item.get('board_status') or item.get('status')) == 'todo'],
            'doing': [item for item in all_items if (item.get('board_status') or item.get('status')) == 'doing'],
            'done': [item for item in all_items if (item.get('board_status') or item.get('status')) == 'done']
        })
    unassigned_issues = [issue_to_board_item(i) for i in all_issues if i.requirement_id is None]
    unassigned_bugs = [bug_to_board_item(b) for b in all_bugs if b.requirement_id is None]
    all_unassigned = unassigned_issues + unassigned_bugs
    swimlanes.append({
        'requirement': None,
        'todo': [item for item in all_unassigned if (item.get('board_status') or item.get('status')) == 'todo'],
        'doing': [item for item in all_unassigned if (item.get('board_status') or item.get('status')) == 'doing'],
        'done': [item for item in all_unassigned if (item.get('board_status') or item.get('status')) == 'done']
    })
    return jsonify({
        'has_sprint': True,
        'project': project.to_dict(),
        'organization': project.organization.to_dict(),
        'sprint': target_sprint.to_dict(),
        'swimlanes': swimlanes
    })
