import inspect
import json
from pathlib import Path

import httpx
import pytest

from opencaselaw.client import OpenCaseLawClient
from opencaselaw.models import Citation, Decision, DecisionSearchResult, Law


def _client_with_handler(
    handler: httpx.MockTransport | httpx.BaseTransport,
) -> OpenCaseLawClient:
    return OpenCaseLawClient(
        base_url="https://example.test/api",
        rate_limit_delay=0,
        transport=handler,
    )


def _json_response(data: object) -> httpx.Response:
    return httpx.Response(200, json=data)


def test_search_decisions_builds_query_and_parses_result() -> None:
    seen_request: httpx.Request | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_request
        seen_request = request
        return _json_response(
            {
                "total": 1,
                "limit": 5,
                "offset": 10,
                "results": [{"decision_id": "bger_4A_747_2012"}],
            }
        )

    client = _client_with_handler(httpx.MockTransport(handler))

    result = client.search_decisions(
        query="Mietrecht",
        court="bger",
        canton="CH",
        language="de",
        date_from="2010-01-01",
        date_to="2020-01-01",
        chamber="I",
        limit=5,
        offset=10,
        sort="date_desc",
        fields="compact",
    )

    assert isinstance(result, DecisionSearchResult)
    assert result.total == 1
    assert seen_request is not None
    assert seen_request.method == "GET"
    assert seen_request.url.path == "/api/decisions"
    assert seen_request.url.params["query"] == "Mietrecht"
    assert seen_request.url.params["court"] == "bger"
    assert seen_request.url.params["limit"] == "5"
    assert seen_request.url.params["offset"] == "10"
    assert "full_text" not in seen_request.url.params


# Every public wrapper with a ``limit`` argument, its required arguments, and the exact
# values expected on the wire when all optional arguments are omitted.
LIMIT_WRAPPERS: dict[str, tuple[tuple[str, ...], dict[str, object]]] = {
    "search_decisions": ((), {"limit": "7", "offset": "0"}),
    "get_citations": (("bger_1",), {"limit": "7"}),
    "find_leading_cases": ((), {"limit": "7"}),
    "search_laws": ((), {"limit": "7"}),
    "search_commentaries": ((), {"limit": "7"}),
    "search_materialien": ((), {"limit": "7"}),
    "search_legislation": ((), {"limit": "7"}),
    "search_botschaft": ((), {"limit": "7"}),
    "lookup": ((), {"limit": "7"}),
    "search_scholarship": ((), {"limit": "7"}),
    "find_scholarship_citing_statute": (("220",), {"sr_number": "220", "limit": "7"}),
    "find_scholarship_citing_decision": (("bger_1",), {"decision_id": "bger_1", "limit": "7"}),
    "mock_decision": (("facts",), {"facts": "facts", "limit": 7}),
}


def test_limit_wrapper_table_is_complete() -> None:
    wrappers_with_limit = {
        name
        for name, method in inspect.getmembers(OpenCaseLawClient, inspect.isfunction)
        if not name.startswith("_") and "limit" in inspect.signature(method).parameters
    }
    assert wrappers_with_limit == set(LIMIT_WRAPPERS)


@pytest.mark.parametrize(
    ("method", "args", "expected"), [(m, *v) for m, v in LIMIT_WRAPPERS.items()]
)
def test_omitted_limit_uses_configured_default_and_unset_options_are_not_sent(
    tmp_path: Path, method: str, args: tuple[str, ...], expected: dict[str, object]
) -> None:
    config_path = tmp_path / "client.yaml"
    config_path.write_text("default_limit: 7\n", encoding="utf-8")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _json_response({"results": []})

    with OpenCaseLawClient(
        config_path=config_path, rate_limit_delay=0, transport=httpx.MockTransport(handler)
    ) as client:
        getattr(client, method)(*args)

    [request] = seen
    sent = json.loads(request.content) if request.method == "POST" else dict(request.url.params)
    assert sent == expected


def test_get_decision_quotes_path_segment_and_parses_result() -> None:
    seen_path = ""
    seen_raw_path = b""

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_path, seen_raw_path
        seen_path = request.url.path
        seen_raw_path = request.url.raw_path
        return _json_response(
            {
                "decision_id": "bger_4A_747_2012",
                "docket_number": "4A_747/2012",
                "full_text": "Text",
            }
        )

    client = _client_with_handler(httpx.MockTransport(handler))

    decision = client.get_decision("BGE 140 III 86", full_text=False)

    assert isinstance(decision, Decision)
    assert decision.docket_number == "4A_747/2012"
    assert seen_path == "/api/decisions/BGE 140 III 86"
    assert seen_raw_path == b"/api/decisions/BGE%20140%20III%2086?full_text=false"


def test_get_law_and_cite_parse_typed_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/laws/OR":
            assert request.url.params["article"] == "41"
            return _json_response(
                {
                    "sr_number": "220",
                    "abbreviation": "OR",
                    "title": "Obligationenrecht",
                    "articles": [{"article_num": "41", "text": "Text"}],
                }
            )
        if request.url.path == "/api/cite":
            assert request.url.params["reference"] == "BGE 140 III 86"
            return _json_response(
                {
                    "decision_id": "bge_BGE_140_III_86",
                    "citation_string_de": "BGE 140 III 86",
                    "exists": True,
                }
            )
        raise AssertionError(f"Unexpected path: {request.url.path}")

    client = _client_with_handler(httpx.MockTransport(handler))

    law = client.get_law("OR", article="41")
    citation = client.cite("BGE 140 III 86")

    assert isinstance(law, Law)
    assert law.articles[0].article_num == "41"
    assert isinstance(citation, Citation)
    assert citation.exists is True


def test_list_courts_accepts_array_response() -> None:
    client = _client_with_handler(
        httpx.MockTransport(
            lambda request: _json_response(
                [{"court": "bger", "name": "Bundesgericht", "count": 10}]
            )
        )
    )

    courts = client.list_courts()
    court_models = client.list_court_models()

    assert courts == [{"court": "bger", "name": "Bundesgericht", "count": 10}]
    assert len(court_models) == 1
    assert court_models[0].court == "bger"


def test_court_models_accept_object_response_with_courts_list() -> None:
    payload = {"courts": [{"court_code": "bger", "decision_count": 3}], "total": 1}
    with _client_with_handler(
        httpx.MockTransport(lambda request: _json_response(payload))
    ) as client:
        assert client.list_courts() == payload
        [court] = client.list_court_models()
    assert (court.court, court.count) == ("bger", 3)


def test_export_methods_return_response_content() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/export.docx"):
            return httpx.Response(200, content=b"docx")
        if request.url.path.endswith("/export.pdf"):
            return httpx.Response(200, content=b"pdf")
        if request.url.path.endswith("/export.bib"):
            return httpx.Response(200, text="@case{test}")
        if request.url.path.endswith("/export.ris"):
            return httpx.Response(200, text="TY  - CASE")
        raise AssertionError(f"Unexpected path: {request.url.path}")

    client = _client_with_handler(httpx.MockTransport(handler))

    assert client.export_docx("bger_4A_747_2012") == b"docx"
    assert client.export_pdf("bger_4A_747_2012") == b"pdf"
    assert client.export_bib("bger_4A_747_2012") == "@case{test}"
    assert client.export_ris("bger_4A_747_2012") == "TY  - CASE"


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("search_decisions", ("Miete",)),
        ("find_relevant_erwaegung", ("bger_1", "A claim")),
        ("mock_decision", ("facts",)),
        ("call_tool", ("search_practice",)),
        ("get_scholarship_full_text", ("pub_1",)),
    ],
)
def test_request_timeout_applies_only_to_that_call(method: str, args: tuple[str, ...]) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _json_response({"results": []})

    with OpenCaseLawClient(
        timeout=12.0, rate_limit_delay=0, transport=httpx.MockTransport(handler)
    ) as client:
        getattr(client, method)(*args, request_timeout=120.0)
        getattr(client, method)(*args)

    assert [request.extensions["timeout"]["read"] for request in seen] == [120.0, 12.0]


def test_atom_feed_returns_text() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/atom/bger.xml"
        return httpx.Response(200, text="<feed />")

    client = _client_with_handler(httpx.MockTransport(handler))

    assert client.atom_feed("bger") == "<feed />"


def test_context_manager_closes_client() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _json_response({"ok": True})

    with _client_with_handler(httpx.MockTransport(handler)) as client:
        assert client.get_statistics() == {"ok": True}

    with pytest.raises(RuntimeError, match="Cannot send a request"):
        client.get_statistics()


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("get_decision", ("",)),
        ("get_decision", (" ",)),
        ("get_decision", (".",)),
        ("get_decision", ("..",)),
        ("get_erwaegung", ("bger_1", "..")),
        ("get_article_history", ("..", "41")),
    ],
)
def test_invalid_path_segment_never_sends_request(method: str, args: tuple[str, ...]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid path segment reached transport")

    with _client_with_handler(httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="Path segment"):
            getattr(client, method)(*args)


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_invalid_request_timeout_never_sends_request(timeout: float) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid timeout reached transport")

    with _client_with_handler(httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError):
            client.search_decisions(request_timeout=timeout)


@pytest.mark.parametrize("payload", [{"courts": "bad"}, {"courts": [42]}, [42]])
def test_court_models_reject_malformed_items(payload: object) -> None:
    with _client_with_handler(
        httpx.MockTransport(lambda request: _json_response(payload))
    ) as client:
        with pytest.raises(ValueError):
            client.list_court_models()


def test_rate_limit_waits_only_for_the_remaining_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    # Clock reads: first start, second check, second start, third check, third start.
    ticks = iter([100.0, 100.25, 101.0, 103.0, 103.0])
    sleeps: list[float] = []
    monkeypatch.setattr("opencaselaw.client.time.monotonic", lambda: next(ticks))
    monkeypatch.setattr("opencaselaw.client.time.sleep", sleeps.append)
    with OpenCaseLawClient(
        rate_limit_delay=1.0,
        transport=httpx.MockTransport(lambda request: _json_response({})),
    ) as client:
        client.get_statistics()
        assert sleeps == []
        client.get_statistics()
        assert sleeps == [0.75]
        client.get_statistics()
    assert sleeps == [0.75]


@pytest.mark.parametrize("status", [404, 429, 500])
def test_http_errors_propagate_without_retry(status: int) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status)

    with _client_with_handler(httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPStatusError) as error:
            client.get_statistics()
    assert error.value.response.status_code == status
    assert len(seen) == 1


def test_empty_base_url_is_not_silently_replaced() -> None:
    with pytest.raises(ValueError, match="base_url"):
        OpenCaseLawClient(base_url="")


def test_trailing_slash_base_url_builds_single_slash_paths() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _json_response({})

    with OpenCaseLawClient(
        base_url=" https://example.test/api/ ",
        rate_limit_delay=0,
        transport=httpx.MockTransport(handler),
    ) as client:
        client.get_statistics()
    assert str(seen[0].url) == "https://example.test/api/statistics"
