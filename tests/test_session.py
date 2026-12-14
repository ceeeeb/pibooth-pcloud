# -*- coding: utf-8 -*-

"""Tests of the pCloud session token: login once, log in again when it expires."""

import io
from unittest import mock

import pibooth_pcloud as plugin


def response(**payload):
    resp = mock.Mock()
    resp.json.return_value = payload
    return resp


LOGIN_OK = response(result=0, auth="token-1")
LOGIN_RENEWED = response(result=0, auth="token-2")
EXPIRED = response(result=2094, error="Invalid 'auth' provided.")
OK = response(result=0, email="booth@example.com")


def client():
    return plugin.PCloudUpload("booth@example.com", "secret", "https://eapi.pcloud.com")


class FakeApi(object):

    """requests.post answering the login and the API calls in turn, and
    keeping the API calls (url, data)."""

    def __init__(self, logins, answers):
        self.logins = list(logins)
        self.answers = list(answers)
        self.calls = []

    def __call__(self, url, data=None, files=None, timeout=None):
        if url.endswith("/login"):
            return self.logins.pop(0)
        self.calls.append((url, data))
        return self.answers.pop(0)

    def tokens(self):
        return [data["auth"] for _url, data in self.calls]


def test_logs_in_once_and_reuses_the_token():
    api = FakeApi([LOGIN_OK], [OK, OK])
    with mock.patch.object(plugin.requests, "post", side_effect=api):
        pcloud = client()
        assert pcloud._call("userinfo")
        assert pcloud._call("userinfo")
    assert api.tokens() == ["token-1", "token-1"]


def test_logs_in_again_once_when_the_token_expired():
    api = FakeApi([LOGIN_OK, LOGIN_RENEWED], [EXPIRED, OK])
    with mock.patch.object(plugin.requests, "post", side_effect=api):
        assert client()._call("userinfo")
    assert api.tokens() == ["token-1", "token-2"]


def test_gives_up_when_the_renewed_token_is_refused_too():
    api = FakeApi([LOGIN_OK, LOGIN_RENEWED], [EXPIRED, EXPIRED])
    with mock.patch.object(plugin.requests, "post", side_effect=api):
        assert client()._call("userinfo") is None
    assert len(api.calls) == 2


def test_a_refused_login_is_a_failure_not_an_empty_result():
    api = FakeApi([response(result=2000, error="Log in failed.")], [])
    with mock.patch.object(plugin.requests, "post", side_effect=api):
        assert client()._call("userinfo") is None
    assert api.calls == []


def test_session_token_never_in_the_url():
    """urllib3 logs every URL: a token there would end up in the logs."""
    api = FakeApi([LOGIN_OK], [OK])
    with mock.patch.object(plugin.requests, "post", side_effect=api), \
            mock.patch.object(plugin.requests, "get") as get:
        assert client()._call("listfolder", {"folderid": 42})
    get.assert_not_called()
    url, data = api.calls[0]
    assert "token-1" not in url
    assert data == {"folderid": 42, "auth": "token-1"}


def test_upload_retry_sends_the_whole_file_again():
    sent = []

    def post(url, data=None, files=None, timeout=None):
        if url.endswith("/login"):
            return LOGIN_OK if not sent else LOGIN_RENEWED
        sent.append(files["file"][1].read())
        return EXPIRED if len(sent) == 1 else OK

    with mock.patch.object(plugin.requests, "post", side_effect=post):
        assert client()._call("uploadfile", files={"file": ("a.jpg", io.BytesIO(b"jpeg"))})
    assert sent == [b"jpeg", b"jpeg"]
