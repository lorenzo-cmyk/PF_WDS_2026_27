"""The response models are the API contract: the dataset fits them, and the schema file is current."""

import json

from app import schemas
from app.openapi import PATH, schema
from laptopfinder import catalogue as C


def test_every_laptop_fits_the_models(catalogue):
    for lp in catalogue.laptops:
        schemas.Card.model_validate(lp.card)
        schemas.CatalogueItem.model_validate({**lp.card, "cells": lp.cells})
        schemas.Datasheet.model_validate(C.datasheet(catalogue, lp))


def test_searches_fit_the_model(catalogue):
    for q in (
        C.Query(),
        C.Query(price=(500, 1500), features=["oled"], sort="perf", dir="desc"),
        C.Query(q="blaz"),
        C.Query(q="zzzzzz"),
        C.Query(use=["gaming"], os=["Windows"], cpu=3),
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
        "/api/laptops?q=blaz",
        "/api/laptops?price=500-1500",
        "/api/laptops/acme-blaze-16-b16-101",
        "/api/laptops/acme-air-14-a14-102",
        "/api/laptops/beta-chromebook-14-c14-106",
        "/api/chat/info",
    ):
        assert not list(_nulls(client.get(url).json())), url


def test_the_schema_file_is_current():
    """Run `uv run python -m app.openapi`, then `npm run api-types` in src/frontend, when this fails."""
    assert json.loads(PATH.read_text(encoding="utf-8")) == schema()
