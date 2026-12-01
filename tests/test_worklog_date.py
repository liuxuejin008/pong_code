import importlib
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest
from flask import current_app
from sqlalchemy import text


@pytest.fixture
def worklog_api(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "worklog.db"}')
    monkeypatch.setenv('SECRET_KEY', 'test-secret')
    app_module = importlib.reload(importlib.import_module('app'))
    app = app_module.create_app()
    app.config.update(TESTING=True)
    context = app.app_context()
    context.push()
    client = app.test_client()
    username = f'user_{uuid4().hex[:8]}'
    client.post('/api/auth/register', json={
        'username': username, 'email': f'{username}@example.com', 'password': 'password123',
    })
    login = client.post('/api/auth/login', json={'username': username, 'password': 'password123'})
    assert login.status_code == 200
    user_id = login.get_json()['user']['id']
    models = importlib.import_module('models')
    db = app_module.db
    org = models.Organization(name='工时组织', owner_id=user_id)
    db.session.add(org)
    db.session.flush()
    project = models.Project(name='工时项目', organization_id=org.id)
    db.session.add(project)
    db.session.flush()
    issue = models.Issue(title='任务', project_id=project.id)
    bug = models.Bug(title='缺陷', description='说明', reporter_id=user_id, project_id=project.id)
    sprint = models.Sprint(name='迭代', project_id=project.id, owner_id=user_id)
    db.session.add_all([issue, bug, sprint])
    db.session.commit()
    endpoints = [
        (f'/api/issues/{issue.id}/worklogs', models.WorkLog),
        (f'/api/bugs/{bug.id}/worklogs', models.BugWorkLog),
        (f'/api/sprints/{sprint.id}/worklogs', models.SprintWorkLog),
    ]
    yield client, endpoints
    db.session.remove()
    context.pop()


@pytest.mark.parametrize(('utc_now', 'expected'), [
    (datetime(2026, 11, 1, 3, 0, tzinfo=timezone.utc), '2026-11-01'),  # 前一天 11:00
    (datetime(2026, 11, 1, 16, 0, tzinfo=timezone.utc), '2026-11-01'),  # 当天 00:00
    (datetime(2026, 11, 2, 2, 59, 59, tzinfo=timezone.utc), '2026-11-01'),
    (datetime(2026, 11, 2, 3, 0, tzinfo=timezone.utc), '2026-11-02'),
    (datetime(2026, 11, 2, 3, 0, 1, tzinfo=timezone.utc), '2026-11-02'),
    (datetime(2027, 1, 1, 2, 0, tzinfo=timezone.utc), '2026-12-31'),
])
def test_missing_date_uses_beijing_eleven_oclock_cutoff(worklog_api, utc_now, expected):
    client, endpoints = worklog_api
    with patch('routes.input_utils.datetime', wraps=datetime) as clock:
        clock.now.side_effect = lambda tz: utc_now.astimezone(tz)
        for url, model in endpoints:
            response = client.post(url, json={'hours': 2, 'description': '工作'})
            assert response.status_code == 201, response.get_json()
            assert response.get_json()['log']['date'] == expected
            assert model.query.get(response.get_json()['log']['id']).date == date.fromisoformat(expected)
        assert clock.now.call_args.args[0].utcoffset(None) == timedelta(hours=8)


@pytest.mark.parametrize('value', [None, ''])
def test_empty_date_is_calculated(worklog_api, value):
    client, endpoints = worklog_api
    now = datetime(2026, 11, 2, 2, 0, tzinfo=timezone.utc)
    with patch('routes.input_utils.datetime', wraps=datetime) as clock:
        clock.now.side_effect = lambda tz: now.astimezone(tz)
        for url, _ in endpoints:
            response = client.post(url, json={'date': value, 'hours': 1})
            assert response.status_code == 201, response.get_json()
            assert response.get_json()['log']['date'] == '2026-11-01'


def test_manual_date_is_preserved(worklog_api):
    client, endpoints = worklog_api
    for url, model in endpoints:
        response = client.post(url, json={'date': '2026-10-15', 'hours': 1.5})
        assert response.status_code == 201, response.get_json()
        assert response.get_json()['log']['date'] == '2026-10-15'
        assert model.query.get(response.get_json()['log']['id']).date == date(2026, 10, 15)


def test_sprint_deadlines_and_issue_creation_time(worklog_api):
    client, _ = worklog_api
    models = importlib.import_module('models')
    db = models.db
    sprint = models.Sprint.query.first()
    response = client.put(f'/api/sprints/{sprint.id}', json={
        'development_deadline': '2026-11-01', 'testing_deadline': '2026-11-03',
    })
    assert response.status_code == 200
    assert response.get_json()['development_deadline'] == '2026-11-01'
    assert client.put(f'/api/sprints/{sprint.id}', json={'name': '更新'}).get_json()['testing_deadline'] == '2026-11-03'
    assert client.put(f'/api/sprints/{sprint.id}', json={'development_deadline': '2026-11-04'}).status_code == 400
    assert client.put(f'/api/sprints/{sprint.id}', json={'testing_deadline': 'invalid'}).status_code == 400

    response = client.post(f'/api/projects/{sprint.project_id}/issues', json={
        'title': '新任务', 'sprint_id': sprint.id, 'task_type': 'development',
    })
    assert response.status_code == 201
    assert response.get_json()['created_at'] is not None
    issue = models.Issue.query.get(response.get_json()['id'])
    issue.created_at = datetime(2026, 11, 1, 15, 59)
    assert issue.to_dict()['after_development_deadline'] is False
    issue.created_at = datetime(2026, 11, 1, 16, 0)
    db.session.commit()
    board_url = f'/api/projects/{sprint.project_id}/board?sprint_id={sprint.id}'
    assert client.get(board_url).get_json()['swimlanes'][0]['todo'][0]['after_development_deadline'] is True
    assert client.put(f'/api/sprints/{sprint.id}', json={'development_deadline': '2026-11-02'}).status_code == 200
    assert client.get(board_url).get_json()['swimlanes'][0]['todo'][0]['after_development_deadline'] is False
    issue.created_at = None
    assert issue.to_dict()['created_at'] is None
    assert issue.to_dict()['after_development_deadline'] is False
    assert client.put(f'/api/sprints/{sprint.id}', json={'development_deadline': None}).get_json()['development_deadline'] is None


def test_issue_type_compatibility_and_testing_deadline(worklog_api):
    client, _ = worklog_api
    models = importlib.import_module('models')
    sprint = models.Sprint.query.first()
    payload = {'title': '兼容旧客户端', 'sprint_id': sprint.id}
    create_url = f'/api/projects/{sprint.project_id}/issues'
    assert client.post(create_url, json={**payload, 'task_type': []}).status_code == 400
    response = client.post(create_url, json=payload)
    assert response.status_code == 201
    issue = response.get_json()
    assert issue['task_type'] is None
    assert not issue['after_development_deadline'] and not issue['after_testing_deadline']
    url = f"/api/issues/{issue['id']}"
    assert client.put(f'/api/sprints/{sprint.id}', json={
        'development_deadline': '2026-11-01', 'testing_deadline': '2026-11-03',
    }).status_code == 200
    assert client.put(url, json={'task_type': 'testing'}).get_json()['task_type'] == 'testing'
    assert client.put(url, json={'status': 'done'}).get_json()['task_type'] == 'testing'
    assert client.put(url, json={'task_type': 'invalid', 'title': '不能修改'}).status_code == 400
    assert client.get(url).get_json()['issue']['title'] == payload['title']

    stored_issue = models.db.session.get(models.Issue, issue['id'])
    for created_at, expected in ((datetime(2026, 11, 3, 15, 59), False), (datetime(2026, 11, 3, 16), True)):
        stored_issue.created_at = created_at
        models.db.session.commit()
        current = client.get(url).get_json()['issue']
        assert current['after_testing_deadline'] is expected
        assert current['after_development_deadline'] is False

    assert client.put(f'/api/sprints/{sprint.id}', json={'status': 'closed'}).status_code == 200
    assert client.get(url).get_json()['issue']['after_testing_deadline'] is True
    assert client.post(f'{url}/assign_sprint', json={'sprint_id': None}).status_code == 200
    assert client.get(url).get_json()['issue']['after_testing_deadline'] is False
    cleared = client.put(url, json={'task_type': None}).get_json()
    assert cleared['task_type'] is None


def test_concurrent_partial_deadline_updates_cannot_reverse_dates(worklog_api):
    client, _ = worklog_api
    models = importlib.import_module('models')
    sprint = models.Sprint.query.first()
    url = f'/api/sprints/{sprint.id}'
    assert client.put(url, json={
        'development_deadline': '2026-11-10', 'testing_deadline': '2026-11-20',
    }).status_code == 200
    routes = importlib.import_module('routes.sprints')
    parse_date = routes.parse_date
    app = current_app._get_current_object()

    def parse_during_concurrent_edit(value, field_name):
        if field_name == 'development_deadline':
            with app.app_context():
                assert client.put(url, json={'testing_deadline': '2026-11-12'}).status_code == 200
        return parse_date(value, field_name)

    with patch.object(routes, 'parse_date', side_effect=parse_during_concurrent_edit):
        response = client.put(url, json={'development_deadline': '2026-11-15', 'name': '不能部分保存'})
    assert response.status_code == 409
    with app.app_context():
        saved = client.get(url).get_json()['sprint']
    assert (saved['development_deadline'], saved['testing_deadline'], saved['name']) == (
        '2026-11-10', '2026-11-12', '迭代',
    )


def test_deadline_migration_handles_another_worker_adding_columns(worklog_api):
    app_module = importlib.import_module('app')
    db = app_module.db
    with db.engine.begin() as connection:
        connection.execute(text('ALTER TABLE sprint DROP COLUMN development_deadline'))
        connection.execute(text('ALTER TABLE sprint DROP COLUMN testing_deadline'))
        connection.execute(text('ALTER TABLE issue DROP COLUMN created_at'))
        connection.execute(text('ALTER TABLE issue DROP COLUMN task_type'))

    inspect = app_module.inspect
    stale_inspector = inspect(db.engine)
    get_columns = stale_inspector.get_columns

    def get_columns_during_concurrent_upgrade(table):
        columns = get_columns(table)
        if table == 'sprint':
            with db.engine.begin() as connection:
                connection.execute(text('ALTER TABLE sprint ADD COLUMN development_deadline DATE'))
        return columns

    with patch.object(stale_inspector, 'get_columns', side_effect=get_columns_during_concurrent_upgrade):
        with patch.object(app_module, 'inspect', side_effect=[stale_inspector, inspect(db.engine)]):
            app_module.ensure_deadline_schema()
    app_module.ensure_deadline_schema()
    with db.engine.connect() as connection:
        assert tuple(connection.execute(text('SELECT name, development_deadline, testing_deadline FROM sprint')).one()) == ('迭代', None, None)
        assert tuple(connection.execute(text('SELECT title, created_at, task_type FROM issue')).one()) == ('任务', None, None)


def test_invalid_manual_date_is_rejected(worklog_api):
    client, endpoints = worklog_api
    for url, model in endpoints:
        response = client.post(url, json={'date': '2026-99-99', 'hours': 1})
        assert response.status_code == 400
        assert '日期格式错误' in response.get_json()['error']
        assert model.query.count() == 0
