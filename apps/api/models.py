from datetime import datetime, timedelta, timezone
import secrets

from sqlalchemy import func
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from extensions import db, login_manager


# Bug 字段字典（前后端共用）
SEVERITY_LABELS = {
    1: '致命',
    2: '严重',
    3: '一般',
    4: '轻微',
    5: '建议',
}
BUG_TYPE_LABELS = {
    'functional': '功能问题',
    'performance': '性能问题',
    'api': '接口问题',
    'security': '安全问题',
    'ui': 'UI 问题',
    'compatibility': '兼容性问题',
    'usability': '易用性问题',
    'config': '配置问题',
    'data': '数据问题',
    'requirement': '需求问题',
}
PRIORITY_LABELS = {
    'critical': '最高',
    'high': '较高',
    'normal': '普通',
    'low': '较低',
    'lowest': '最低',
}
PLATFORM_LABELS = {
    'server': '服务端',
    'h5': 'H5',
    'android': 'Android',
    'ios': 'IOS',
    'harmony': '鸿蒙',
    'pc_web': 'PCWeb端',
}
DISCOVERY_PHASE_LABELS = {
    'smoke': '冒烟测试',
    'round_1': '第一轮测试',
    'round_2': '第二轮测试',
    'regression': '回归测试',
    'acceptance': '验收阶段',
    'integration': '组件（服务）集成测试阶段',
    'gray': '灰度阶段',
    'production': '线上阶段',
}
DISCOVERY_CHANNEL_LABELS = {
    'user_feedback': '用户反馈',
    'monitoring': '监控工具',
    'log': '日志',
    'sprint': '迭代发现',
}


def generate_cli_token():
    """生成 256 位随机 CLI 凭证，服务端按用户选择保存明文。"""
    return secrets.token_hex(32)


def _utc_isoformat(value):
    """将数据库中的 naive UTC 时间序列化为带 UTC 标记的 ISO 8601。"""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat().replace('+00:00', 'Z')


# Association Table for Organization Members
organization_members = db.Table('organization_members',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('organization_id', db.Integer, db.ForeignKey('organization.id'), primary_key=True),
    db.Column('role', db.String(20), default='member')  # 'admin', 'member'
)

# Association Table for Team Members
team_members = db.Table('team_members',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('team_id', db.Integer, db.ForeignKey('team.id'), primary_key=True),
    db.Column('role', db.String(20), default='member')  # 'leader', 'member'
)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), index=True, unique=True)
    email = db.Column(db.String(120), index=True, unique=True)
    password_hash = db.Column(db.String(255))
    cli_token = db.Column(db.String(64), index=True, unique=True, default=lambda: generate_cli_token())
    
    # Relationships
    organizations = db.relationship('Organization', secondary=organization_members,
                                    backref=db.backref('members', lazy='dynamic'))
    assigned_issues = db.relationship('Issue', backref='assignee', lazy='dynamic')
    owned_organizations = db.relationship('Organization', backref='owner', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email
        }

    def __repr__(self):
        return f'<User {self.username}>'

@login_manager.user_loader
def load_user(id):
    return User.query.get(int(id))

class Organization(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    
    projects = db.relationship('Project', backref='organization', lazy='dynamic')

    def to_dict(self):
        done_issues_count = db.session.query(func.count(Issue.id)).join(
            Project, Issue.project_id == Project.id
        ).filter(
            Project.organization_id == self.id,
            Issue.status == 'done'
        ).scalar() or 0
        return {
            'id': self.id,
            'name': self.name,
            'owner_id': self.owner_id,
            'owner_name': self.owner.username if self.owner else None,
            'projects_count': self.projects.count(),
            'done_issues_count': done_issues_count
        }

    def __repr__(self):
        return f'<Organization {self.name}>'

class Team(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64))
    description = db.Column(db.Text)
    organization_id = db.Column(db.Integer, db.ForeignKey('organization.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    organization = db.relationship('Organization', backref=db.backref('teams', lazy='dynamic'))
    members = db.relationship('User', secondary=team_members, backref=db.backref('teams', lazy='dynamic'))

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'organization_id': self.organization_id,
            'members_count': len(self.members),
            'created_at': _utc_isoformat(self.created_at)
        }

    def __repr__(self):
        return f'<Team {self.name}>'

class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64))
    description = db.Column(db.Text)
    organization_id = db.Column(db.Integer, db.ForeignKey('organization.id'))
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=True)
    feishu_webhook_url = db.Column(db.Text, nullable=True)
    feishu_webhook_secret = db.Column(db.Text, nullable=True)
    
    sprints = db.relationship('Sprint', backref='project', lazy='dynamic')
    issues = db.relationship('Issue', backref='project', lazy='dynamic')
    team = db.relationship('Team', backref=db.backref('projects', lazy='dynamic'))

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'organization_id': self.organization_id,
            'team_id': self.team_id,
            'team_name': self.team.name if self.team else None,
            'issues_count': self.issues.count(),
            'sprints_count': self.sprints.count(),
            'feishu_bot_configured': bool(self.feishu_webhook_url),
        }

    def __repr__(self):
        return f'<Project {self.name}>'

class Sprint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64))
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    development_deadline = db.Column(db.Date)
    testing_deadline = db.Column(db.Date)
    status = db.Column(db.String(20), default='active') # open, active, closed
    description = db.Column(db.Text)
    goal = db.Column(db.Text)
    category = db.Column(db.String(50)) # e.g., 'Product', 'Tech'
    code_prefix = db.Column(db.String(3), unique=True, nullable=True)
    next_item_number = db.Column(db.Integer, nullable=True)
    
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'))
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    
    issues = db.relationship('Issue', backref='sprint', lazy='dynamic')
    work_logs = db.relationship('SprintWorkLog', backref='sprint', lazy='dynamic')
    owner = db.relationship('User', backref='owned_sprints')

    def to_dict(self):
        total_issues = self.issues.count()
        done_issues = self.issues.filter_by(status='done').count()
        progress = int((done_issues / total_issues * 100)) if total_issues > 0 else 0
        issue_hours = db.session.query(func.coalesce(func.sum(WorkLog.hours), 0)).join(
            Issue, WorkLog.issue_id == Issue.id
        ).filter(Issue.sprint_id == self.id).scalar() or 0
        sprint_hours = db.session.query(func.coalesce(func.sum(SprintWorkLog.hours), 0)).filter(
            SprintWorkLog.sprint_id == self.id
        ).scalar() or 0
        # 添加缺陷工时统计（包括直接关联和通过需求间接关联的缺陷）
        # 1. 直接关联到迭代的缺陷工时
        direct_bug_hours = db.session.query(func.coalesce(func.sum(BugWorkLog.hours), 0)).join(
            Bug, BugWorkLog.bug_id == Bug.id
        ).filter(Bug.sprint_id == self.id).scalar() or 0
        # 2. 通过需求间接关联到迭代的缺陷工时
        indirect_bug_hours = db.session.query(func.coalesce(func.sum(BugWorkLog.hours), 0)).join(
            Bug, BugWorkLog.bug_id == Bug.id
        ).join(
            Requirement, Bug.requirement_id == Requirement.id
        ).filter(
            Requirement.sprint_id == self.id,
            Bug.sprint_id.is_(None)  # 避免重复计算直接关联的
        ).scalar() or 0
        bug_hours = float(direct_bug_hours) + float(indirect_bug_hours)
        time_spent = round(float(issue_hours) + float(sprint_hours) + float(bug_hours), 1)
        
        # Map DB status to UI friendly status/Chinese if needed, or keep simple
        # For this demo, let's keep English internal but maybe add display label
        status_label = '未开始'
        if self.status == 'active':
            status_label = '进行中'
        elif self.status == 'closed':
            status_label = '已完成'
            
        return {
            'id': self.id,
            'name': self.name,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'development_deadline': self.development_deadline.isoformat() if self.development_deadline else None,
            'testing_deadline': self.testing_deadline.isoformat() if self.testing_deadline else None,
            'status': self.status,
            'status_label': status_label,
            'progress': progress,
            'time_spent': time_spent,
            'project_id': self.project_id,
            'description': self.description,
            'goal': self.goal,
            'category': self.category,
            'code_prefix': self.code_prefix,
            'owner_id': self.owner_id,
            'owner_name': self.owner.username if self.owner else None
        }

    def __repr__(self):
        return f'<Sprint {self.name}>'

class Issue(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120))
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default='todo') # todo, doing, done
    priority = db.Column(db.Integer, default=3) # 1 (High) to 5 (Low)
    time_estimate = db.Column(db.Float, default=0)  # 预估工时（小时，支持 0.5）
    item_code = db.Column(db.String(16), nullable=True)
    created_at = db.Column(db.DateTime, nullable=True)
    task_type = db.Column(db.String(11), nullable=True)

    assignee_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'))
    sprint_id = db.Column(db.Integer, db.ForeignKey('sprint.id'), nullable=True)
    requirement_id = db.Column(db.Integer, db.ForeignKey('requirement.id'), nullable=True)
    
    work_logs = db.relationship('WorkLog', backref='issue', lazy='dynamic')
    requirement = db.relationship('Requirement', backref='issues')

    def to_dict(self):
        deadline = None
        if self.sprint and self.task_type in ('development', 'testing'):
            deadline = getattr(self.sprint, f'{self.task_type}_deadline')
        after_deadline = bool(
            self.created_at and deadline
            and (self.created_at + timedelta(hours=8)).date() > deadline
        )
        return {
            'id': self.id,
            'title': self.title,
            'item_code': self.item_code,
            'created_at': _utc_isoformat(self.created_at),
            'task_type': self.task_type,
            'after_development_deadline': self.task_type == 'development' and after_deadline,
            'after_testing_deadline': self.task_type == 'testing' and after_deadline,
            'description': self.description,
            'status': self.status,
            'priority': self.priority,
            'time_estimate': self.time_estimate,
            'time_spent': round(sum(float(log.hours) for log in self.work_logs), 1),
            'assignee_id': self.assignee_id,
            'assignee_name': self.assignee.username if self.assignee else None,
            'project_id': self.project_id,
            'sprint_id': self.sprint_id,
            'requirement_id': self.requirement_id,
            'requirement_title': self.requirement.title if self.requirement else None
        }

    def __repr__(self):
        return f'<Issue {self.title}>'

class SprintWorkLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sprint_id = db.Column(db.Integer, db.ForeignKey('sprint.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(db.Date, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    hours = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(255))

    user = db.relationship('User', backref='sprint_work_logs')

    def to_dict(self):
        return {
            'id': self.id,
            'sprint_id': self.sprint_id,
            'user_id': self.user_id,
            'user_name': self.user.username,
            'date': self.date.isoformat(),
            'created_at': _utc_isoformat(self.created_at),
            'hours': self.hours,
            'description': self.description
        }

class WorkLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    issue_id = db.Column(db.Integer, db.ForeignKey('issue.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(db.Date, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    hours = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(255))
    
    user = db.relationship('User', backref='work_logs')

    def to_dict(self):
        return {
            'id': self.id,
            'issue_id': self.issue_id,
            'user_id': self.user_id,
            'user_name': self.user.username,
            'date': self.date.isoformat(),
            'created_at': _utc_isoformat(self.created_at),
            'hours': self.hours,
            'description': self.description
        }

class Requirement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    priority = db.Column(db.Integer, default=3)  # 1 (最高) to 5 (最低)
    expected_delivery_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(20), default='pending')  # pending, in_progress, testing, completed
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Foreign keys
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    creator_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    sprint_id = db.Column(db.Integer, db.ForeignKey('sprint.id'), nullable=True)
    
    # Relationships
    creator = db.relationship('User', backref='created_requirements')
    project = db.relationship('Project', backref='requirements')
    sprint = db.relationship('Sprint', backref='requirements')
    
    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'content': self.content,
            'priority': self.priority,
            'expected_delivery_date': self.expected_delivery_date.isoformat() if self.expected_delivery_date else None,
            'status': self.status,
            'created_at': _utc_isoformat(self.created_at),
            'updated_at': _utc_isoformat(self.updated_at),
            'project_id': self.project_id,
            'creator_id': self.creator_id,
            'creator_name': self.creator.username if self.creator else None,
            'sprint_id': self.sprint_id,
            'sprint_name': self.sprint.name if self.sprint else None
        }
    
    def __repr__(self):
        return f'<Requirement {self.title}>'


class BugWorkLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    bug_id = db.Column(db.Integer, db.ForeignKey('bug.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(db.Date, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    hours = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(255))
    
    user = db.relationship('User', backref='bug_work_logs')

    def to_dict(self):
        return {
            'id': self.id,
            'bug_id': self.bug_id,
            'user_id': self.user_id,
            'user_name': self.user.username,
            'date': self.date.isoformat(),
            'created_at': _utc_isoformat(self.created_at),
            'hours': self.hours,
            'description': self.description
        }


class BugEvidenceAttachment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    evidence_id = db.Column(db.Integer, db.ForeignKey('bug_evidence.id'), nullable=False)
    file_name = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(120), nullable=False)
    file_size = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'file_name': self.file_name,
            'file_path': self.file_path,
            'mime_type': self.mime_type,
            'file_size': self.file_size,
            'created_at': _utc_isoformat(self.created_at),
            'url': f'/static/{self.file_path.lstrip("/")}'
        }


class BugEvidence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    bug_id = db.Column(db.Integer, db.ForeignKey('bug.id'), nullable=False)
    creator_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    comment = db.Column(db.Text, nullable=True)
    stack_trace = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    creator = db.relationship('User', backref='bug_evidences')
    attachments = db.relationship(
        'BugEvidenceAttachment',
        backref='evidence',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )

    def to_dict(self):
        return {
            'id': self.id,
            'bug_id': self.bug_id,
            'creator_id': self.creator_id,
            'creator_name': self.creator.username if self.creator else None,
            'comment': self.comment,
            'stack_trace': self.stack_trace,
            'created_at': _utc_isoformat(self.created_at),
            'attachments': [attachment.to_dict() for attachment in self.attachments.order_by(BugEvidenceAttachment.id.asc()).all()]
        }


class Bug(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    severity = db.Column(db.Integer, default=3)  # 1 (致命) to 5 (建议)
    status = db.Column(db.String(20), default='open')  # open, in_progress, fixed, closed (verified), rejected
    bug_type = db.Column(db.String(32), nullable=False, default='functional')  # 缺陷类型
    priority = db.Column(db.String(16), nullable=False, default='normal')  # 紧急程度（与 severity 严重程度正交）
    platform = db.Column(db.String(32), nullable=False, default='server')  # 缺陷平台
    discovery_phase = db.Column(db.String(32), nullable=False, default='round_1')  # 发现阶段
    discovery_channel = db.Column(db.String(32), nullable=True)  # 发现渠道（非必填）
    steps_to_reproduce = db.Column(db.Text, nullable=True)  # 复现步骤
    time_estimate = db.Column(db.Float, default=0)  # 预估工时
    expected_result = db.Column(db.Text, nullable=True)  # 期望结果
    actual_result = db.Column(db.Text, nullable=True)  # 实际结果
    environment = db.Column(db.String(200), nullable=True)  # 环境信息
    latest_stack_trace = db.Column(db.Text, nullable=True)  # 最近一条关键堆栈
    evidence_count = db.Column(db.Integer, default=0)  # 证据数
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    resolved_at = db.Column(db.DateTime, nullable=True)  # 解决时间
    item_code = db.Column(db.String(16), nullable=True)
    
    # Foreign keys
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    reporter_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    assignee_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    sprint_id = db.Column(db.Integer, db.ForeignKey('sprint.id'), nullable=True)
    requirement_id = db.Column(db.Integer, db.ForeignKey('requirement.id'), nullable=True)
    
    # Relationships
    reporter = db.relationship('User', foreign_keys=[reporter_id], backref='reported_bugs')
    assignee = db.relationship('User', foreign_keys=[assignee_id], backref='assigned_bugs')
    project = db.relationship('Project', backref='bugs')
    sprint = db.relationship('Sprint', backref='bugs')
    requirement = db.relationship('Requirement', backref='bugs')
    work_logs = db.relationship('BugWorkLog', backref='bug', lazy='dynamic')
    evidences = db.relationship('BugEvidence', backref='bug', lazy='dynamic', cascade='all, delete-orphan')
    
    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'item_code': self.item_code,
            'description': self.description,
            'severity': self.severity,
            'status': self.status,
            'bug_type': self.bug_type,
            'priority': self.priority,
            'platform': self.platform,
            'discovery_phase': self.discovery_phase,
            'discovery_channel': self.discovery_channel,
            'steps_to_reproduce': self.steps_to_reproduce,
            'expected_result': self.expected_result,
            'actual_result': self.actual_result,
            'environment': self.environment,
            'latest_stack_trace': self.latest_stack_trace,
            'evidence_count': self.evidence_count or 0,
            'time_estimate': self.time_estimate,
            'time_spent': round(sum(float(log.hours) for log in self.work_logs), 1),
            'created_at': _utc_isoformat(self.created_at),
            'updated_at': _utc_isoformat(self.updated_at),
            'resolved_at': _utc_isoformat(self.resolved_at),
            'project_id': self.project_id,
            'reporter_id': self.reporter_id,
            'reporter_name': self.reporter.username if self.reporter else None,
            'assignee_id': self.assignee_id,
            'assignee_name': self.assignee.username if self.assignee else None,
            'sprint_id': self.sprint_id,
            'sprint_name': self.sprint.name if self.sprint else None,
            'requirement_id': self.requirement_id,
            'requirement_title': self.requirement.title if self.requirement else None
        }
    
    def __repr__(self):
        return f'<Bug {self.title}>'
