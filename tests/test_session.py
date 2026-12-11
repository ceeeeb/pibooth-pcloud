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


def test_logs_in_once_and_reuses_the_token():
    with mock.patch.object(plugin.requests, "post", return_value=LOGIN_OK) as post, \
            mock.patch.object(plugin.requests, "get", return_value=OK) as get:
        pcloud = client()
        assert pcloud._call("userinfo")
        assert pcloud._call("userinfo")
    assert post.call_count == 1
    assert [c.kwargs["params"]["auth"] for c in get.call_args_list] == ["token-1", "token-1"]


def test_logs_in_again_once_when_the_token_expired():
    with mock.patch.object(plugin.requests, "post", side_effect=[LOGIN_OK, LOGIN_RENEWED]), \
            mock.patch.object(plugin.requests, "get", side_effect=[EXPIRED, OK]) as get:
        assert client()._call("userinfo")
    assert [c.kwargs["params"]["auth"] for c in get.call_args_list] == ["token-1", "token-2"]


def test_gives_up_when_the_renewed_token_is_refused_too():
    with mock.patch.object(plugin.requests, "post", side_effect=[LOGIN_OK, LOGIN_RENEWED]), \
            mock.patch.object(plugin.requests, "get", side_effect=[EXPIRED, EXPIRED]) as get:
        assert client()._call("userinfo") is None
    assert get.call_count == 2


def test_a_refused_login_is_a_failure_not_an_empty_result():
    refused = response(result=2000, error="Log in failed.")
    with mock.patch.object(plugin.requests, "post", return_value=refused), \
            mock.patch.object(plugin.requests, "get") as get:
        assert client()._call("userinfo") is None
    get.assert_not_called()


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
