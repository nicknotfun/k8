#!/usr/bin/env python3
"""Fetch and mutate Kubernetes Python client swagger specs.

This script downloads the upstream swagger.json file for a supplied git ref,
applies the custom mutations that are checked into this repository, and writes
the result to swagger.json by default.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


RAW_BASE_URL = (
    "https://raw.githubusercontent.com/kubernetes-client/python/refs/heads/{ref}/scripts/swagger.json"
)

INT_OR_STRING_DEFINITION = {
    "description": "It's an int or a string.",
    "oneOf": [
        {"type": "integer"},
        {"type": "string"},
    ],
}

HTTP_GET_ACTION_PORT_PATH: tuple[str | int, ...] = (
    "definitions",
    "v1.HTTPGetAction",
    "properties",
    "port",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "ref",
        help="Git reference to fetch from (e.g. release-29.0).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent / "swagger.json",
        help="Where to write the mutated swagger.json (default: %(default)s).",
    )
    return parser.parse_args()


def fetch_swagger(ref: str) -> dict[str, Any]:
    url = RAW_BASE_URL.format(ref=ref)
    request = Request(url, headers={"User-Agent": "k8-swagger-fetcher"})
    try:
        with urlopen(request) as response:
            content = response.read()
    except HTTPError as exc:
        raise SystemExit(f"Failed to fetch {url} (HTTP {exc.code}): {exc.reason}") from exc
    except URLError as exc:
        raise SystemExit(f"Failed to fetch {url}: {exc.reason}") from exc

    try:
        return json.loads(content.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Unable to parse swagger.json from {url}: {exc}") from exc


def ensure_int_or_string_definition(spec: dict[str, Any]) -> None:
    definitions = spec.setdefault("definitions", {})

    existing = definitions.get("v1.IntOrString")
    if existing == INT_OR_STRING_DEFINITION:
        return

    if "v1.IntOrString" in definitions:
        definitions["v1.IntOrString"] = INT_OR_STRING_DEFINITION
        return

    new_definitions = {"v1.IntOrString": INT_OR_STRING_DEFINITION}
    new_definitions.update(definitions)
    spec["definitions"] = new_definitions


def mutate_int_or_string_nodes(spec: dict[str, Any]) -> None:
    def walk(node: Any, path: tuple[str | int, ...]) -> None:
        if isinstance(node, dict):
            if node.get("format") == "int-or-string":
                if path == HTTP_GET_ACTION_PORT_PATH:
                    description = node.get("description")
                    node.clear()
                    node["$ref"] = "#/definitions/v1.IntOrString"
                    if description is not None:
                        node["description"] = description
                else:
                    if node.get("type") != "string":
                        node["type"] = "string"
            for key, value in list(node.items()):
                walk(value, (*path, key))
        elif isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, (*path, index))

    walk(spec, ())


def mutate_spec(spec: dict[str, Any]) -> dict[str, Any]:
    ensure_int_or_string_definition(spec)
    mutate_int_or_string_nodes(spec)
    return spec


def write_spec(spec: dict[str, Any], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(spec, indent=2), encoding="utf-8")


def main() -> None:
    args = parse_args()
    spec = fetch_swagger(args.ref)
    mutated = mutate_spec(spec)
    write_spec(mutated, args.output)


if __name__ == "__main__":
    main()
