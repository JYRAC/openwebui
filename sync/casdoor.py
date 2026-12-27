"""Casdoor の内部口 B から所属を読む。応答には個人情報があるので出力しない。"""
import os

import requests

ORG = 'JYRAC'
BAO = 'https://openbao.netbird.cloud:8210/v1'
CASDOOR = 'https://auth.jyrac.stki.org:8444'


def _json(step, r):
    if not r.ok:
        raise SystemExit(f'{step} 失敗: HTTP {r.status_code}')
    return r.json()


def _admin_client(ca):
    """GitHub の OIDC で OpenBao に入り、管理者アプリの資格情報を読む。"""
    r = requests.get(os.environ['ACTIONS_ID_TOKEN_REQUEST_URL'] + '&audience=https://openbao.jyrac.stki.org',
                     headers={'Authorization': f"bearer {os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']}"}, timeout=30)
    jwt = _json('OIDC トークンの取得', r)['value']
    r = requests.post(f'{BAO}/auth/jwt/login', json={'role': 'rag-sync', 'jwt': jwt}, verify=ca, timeout=60)
    head = {'X-Vault-Token': _json('OpenBao ログイン', r)['auth']['client_token']}
    try:
        r = requests.get(f'{BAO}/kv/data/secrets/casdoor/admin-client', headers=head, verify=ca, timeout=60)
        data = _json('資格情報の取得', r)['data']['data']
        return data['client_id'], data['client_secret']
    finally:
        requests.post(f'{BAO}/auth/token/revoke-self', headers=head, verify=ca, timeout=30)


def _list(path, auth, ca):
    rows = {}
    for page in range(1, 1000):
        r = requests.get(f'{CASDOOR}/api/{path}', params={'owner': ORG, 'p': page, 'pageSize': 200},
                         auth=auth, verify=ca, timeout=120)
        body = _json(path, r)
        if body.get('status') != 'ok':
            raise SystemExit(f'{path} 失敗: Casdoor がエラーを返しました')
        batch = body.get('data') or []
        before = len(rows)
        rows.update({x['name']: x for x in batch})
        if len(batch) < 200 or len(rows) == before:
            break
    return list(rows.values())


def memberships(users, groups):
    """(有効なユーザーのメール, {(ユーザー, グループのアドレス)}) を返す。親グループもたどる。"""
    by_name = {g['name']: g for g in groups}
    emails, pairs = set(), set()
    for u in users:
        email = (u.get('email') or '').lower()
        if (u.get('owner') != ORG or u.get('isDeleted') or u.get('isForbidden') or not email
                or not (u.get('properties') or {}).get('googleDirectoryId')):
            continue
        emails.add(email)
        todo = [g.split('/')[-1] for g in u.get('groups') or []]
        seen = set()
        while todo:
            name = todo.pop()
            group = by_name.get(name)
            if name in seen or not group or not group.get('isEnabled'):
                continue  # 無効なグループは、その先の親もたどらない
            seen.add(name)
            address = (group.get('contactEmail') or '').lower()
            if address and (group.get('properties') or {}).get('googleGroupId'):
                pairs.add((email, address))
            todo.append(group.get('parentId') or '')
    return emails, pairs


def fetch():
    ca = os.environ['SYNC_CA_FILE']
    auth = _admin_client(ca)
    emails, pairs = memberships(_list('get-users', auth, ca), _list('get-groups', auth, ca))
    if not emails:
        raise SystemExit('有効なユーザーが 0 件です。rag.db は更新しません。')
    return emails, pairs
