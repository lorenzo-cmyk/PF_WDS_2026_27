"""The response models are the API contract: the real data fits them, and the schema file is current."""

import json

from app import schemas
from app.openapi import PATH, schema
from phonefinder import catalogue as C


def test_every_phone_fits_the_models(catalogue):
    for ph in catalogue.phones:
        schemas.Card.model_validate(ph.card)
        schemas.CatalogueItem.model_validate({**ph.card, "cells": ph.cells})
        schemas.Datasheet.model_validate(C.datasheet(catalogue, ph))


def test_every_combos_block_fits_the_model(catalogue):
    for caps in catalogue.combos.values():
        schemas.Capabilities.model_validate(caps)


def test_searches_fit_the_model(catalogue):
    for q in (
        C.Query(),
        C.Query(price=(100, 300), features=["5g"], sort="price"),
        C.Query(q="samsng"),
        C.Query(q="zzzzzz"),
    ):
        schemas.CatalogueResponse.model_validate(C.search(catalogue, q))
        schemas.CatalogueResponse.model_validate(C.search(catalogue, q, with_items=False))


def _nulls(x, path=""):
    if x is None:
        yield path
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from _nulls(v, f"{path}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _nulls(v, f"{path}[{i}]")


def test_responses_carry_no_nulls(client):
    for url in (
        "/api/phones?q=samsng",
        "/api/phones?price=100-300",
        "/api/phones/apple_iphone_15-12559",
        "/api/chat/info",
    ):
        assert not list(_nulls(client.get(url).json())), url


def test_the_schema_file_is_current():
    """Run `uv run python -m app.openapi`, then `npm run api-types` in src/frontend, when this fails."""
    assert json.loads(PATH.read_text(encoding="utf-8")) == schema()
