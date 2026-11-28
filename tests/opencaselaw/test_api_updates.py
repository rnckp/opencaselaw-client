"""Regression cases derived from the deployed September 2026 API contracts."""

import json

import httpx
import pytest

from opencaselaw import Law, OpenCaseLawAPIError, OpenCaseLawClient, OpenCaseLawToolError
from opencaselaw.models import DecisionSearchResult


@pytest.mark.parametrize(
    ("research", "path"), [(False, "/api/openapi.json"), (True, "/api/research/openapi.json")]
)
def test_get_openapi_selects_application_or_research_schema(research: bool, path: str) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"paths": {}})

    with OpenCaseLawClient(rate_limit_delay=0, transport=httpx.MockTransport(handler)) as client:
        assert client.get_openapi(research=research) == {"paths": {}}
    assert [(request.url.path, request.url.query) for request in seen] == [(path, b"")]


@pytest.mark.parametrize(
    "arguments", [{"top_k": 2}, {"max_paragraphs": 2}, {"top_k": 2, "max_paragraphs": 2}]
)
def test_relevant_erwaegung_sends_top_k(arguments: dict) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert dict(request.url.params) == {"claim": "A claim", "top_k": "2"}
        return httpx.Response(200, json={"matches": []})

    with OpenCaseLawClient(rate_limit_delay=0, transport=httpx.MockTransport(handler)) as client:
        assert client.find_relevant_erwaegung("test", "A claim", **arguments) == {"matches": []}


def test_conflicting_erwaegung_aliases_and_obsolete_filter_do_not_send_requests() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid options must not send an unfiltered request")

    with OpenCaseLawClient(rate_limit_delay=0, transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="top_k"):
            client.find_relevant_erwaegung("test", "claim", max_paragraphs=2, top_k=3)
        with pytest.raises(ValueError, match="decision_type"):
            client.search_decisions(decision_type="Urteil")


@pytest.mark.parametrize(
    ("arguments", "body"),
    [
        ({"query": "Mehrwertsteuer", "limit": 2}, {"query": "Mehrwertsteuer", "limit": 2}),
        (None, {}),
    ],
)
def test_tool_arguments_are_a_json_body(arguments: dict | None, body: dict) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/tool/search_practice"
        assert json.loads(request.content) == body
        assert not request.url.query
        return httpx.Response(200, json={"results": []})

    with OpenCaseLawClient(rate_limit_delay=0, transport=httpx.MockTransport(handler)) as client:
        assert client.call_tool("search_practice", arguments) == {"results": []}


def test_tool_error_is_not_reported_as_success() -> None:
    payload = {"_is_error": True, "error": "Tool could not complete"}
    with OpenCaseLawClient(
        rate_limit_delay=0,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
    ) as client:
        # Callers that handle API errors generically must also catch tool failures.
        with pytest.raises(OpenCaseLawAPIError) as error:
            client.call_tool("search_practice", {})
    assert type(error.value) is OpenCaseLawToolError
    assert error.value.payload == payload


def test_cantonal_law_and_xml_use_the_documented_routes() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/laws/StG/ZH":
            assert dict(request.url.params) == {"article": "12", "language": "de"}
            return httpx.Response(200, json={"sr_number": "631.1", "canton": "ZH"})
        assert request.url.path == "/api/laws/OR"
        assert dict(request.url.params) == {"article": "41", "format": "xml", "language": "de"}
        return httpx.Response(
            200, text="<akomaNtoso />", headers={"content-type": "application/xml"}
        )

    with OpenCaseLawClient(rate_limit_delay=0, transport=httpx.MockTransport(handler)) as client:
        assert client.get_cantonal_law("StG", "ZH", article="12", language="de").canton == "ZH"
        assert client.get_law_xml("OR", article="41", language="de") == "<akomaNtoso />"


def test_search_metadata_preserves_uncertainty_and_server_continuation() -> None:
    result = DecisionSearchResult.from_json(
        {
            "total": 125,
            "total_is_lower_bound": True,
            "results": [{"decision_id": "test"}],
            "returned": 1,
            "limit": 3,
            "offset": 0,
            "has_more": True,
            "next_offset": 1,
            "degraded": True,
            "note": "Time budget reached",
            "publication_window_decided_from": "2025-04-23",
        }
    )
    assert result.total_is_lower_bound is True
    assert result.returned == 1
    assert result.has_more is True
    assert result.next_offset == 1
    assert result.degraded is True
    assert result.note == "Time budget reached"
    assert result.publication_window_decided_from == "2025-04-23"
    legacy = DecisionSearchResult.from_json({"results": []})
    assert legacy.total_is_lower_bound is None
    assert legacy.has_more is None
    assert legacy.publication_window_decided_from is None


def test_law_accepts_documented_table_of_contents_and_empty_text() -> None:
    law = Law.from_json(
        {
            "sr_number": "220",
            "articles": [
                {"article_num": "1", "heading": "Title"},
                {"article_num": "2", "text": "", "text_status": "empty"},
            ],
        }
    )
    assert law.articles[0].text is None
    assert law.articles[1].text == ""
    assert law.articles[1].text_status == "empty"
    assert Law.from_json({"sr_number": "220", "articles": None}).articles is None
