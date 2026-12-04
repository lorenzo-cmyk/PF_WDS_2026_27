"""
Pydantic model of the documents written by combos.py (data/parsed/combos.jsonl): one
per phone of aizhen-93's list of LTE CA / EN-DC combos measured on Taiwan's networks.

Same rules as base_models.py: optional fields are omitted, never null.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from .base_models import Model, PosInt, Sha256, Slug, Text, Timestamp

# 支援 / V / 有支援, 不支援 / X, 半支援, 待確認 / 等待分析
Support = Literal["yes", "no", "partial", "to_check"]
NrBand = Annotated[int, Field(ge=1, le=512)]


class Combo(Model):
    """One EN-DC combo: 'n78+n28+LTE 3CA', 'n78+LTE 1CC', '不支援n78+n1+LTE'."""

    nr: list[NrBand] = Field(
        min_length=1, description="NR bands, as written ('n78+n78' is intra-band NR CA)"
    )
    lte_cc: PosInt | None = Field(
        None,
        description="LTE component carriers; absent when not given ('?CA'). An unsupported "
        "combo should have none: the parser reports it if the list gives one",
    )
    supported: bool


class Operator(Model):
    """What a phone does on one operator's network."""

    lte_ca: Support | None = Field(None, description="LTE carrier aggregation")
    lte_ca_max: Annotated[int, Field(ge=2)] | None = Field(
        None, description="most LTE carriers aggregated ('4CA' -> 4)"
    )
    nr_nsa: Support | None = Field(None, description="5G NR non-standalone")
    endc: Support | None = Field(None, description="when the list gives no combos")
    endc_combos: list[Combo] | None = Field(None, min_length=1)
    endc_other: list[Text] | None = Field(
        None, description="items that are not combos: remarks, or not understood"
    )


class Operators(Model):
    """Chunghwa Telecom, Far EasTone, Taiwan Mobile."""

    cht: Operator | None = None
    fet: Operator | None = None
    twm: Operator | None = None


class SupportedCombo(Model):
    """An EN-DC combo supported on at least one operator."""

    nr: list[NrBand] = Field(min_length=1, description="NR bands, sorted")
    lte_cc: PosInt | None = Field(
        None, description="most LTE component carriers seen with it; absent when not given"
    )


class Capabilities(Model):
    """What the phone supports, whatever the operator: the best of the three. Network
    limits (FET and TWM aggregate at most 4 LTE carriers, CHT 5) make the figures
    lower bounds. Only what is supported is listed."""

    lte_ca_max: Annotated[int, Field(ge=2)] | None = Field(
        None,
        description="most LTE carriers aggregated, from the LTE CA columns; the carriers "
        "seen with EN-DC combos are in endc_combos[].lte_cc and can be more",
    )
    nr_nsa: Literal["yes", "partial"] | None = None
    nr_bands: list[NrBand] | None = Field(
        None, min_length=1, description="NR bands of the supported EN-DC combos, sorted"
    )
    nr_ca_intra: Literal[True] | None = Field(None, description="NR CA in one band (n78+n78)")
    nr_ca_inter: Literal[True] | None = Field(None, description="NR CA across bands (n78+n28)")
    endc_combos: list[SupportedCombo] | None = Field(None, min_length=1)


class ComboSource(Model):
    """Where the row comes from."""

    file: Literal["combos/phone-combo-data.js"]
    url: Text
    sheet: Text = Field(description="the spreadsheet the list is exported from")
    updated: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    row: PosInt = Field(description="position in the list")
    sha256: Sha256
    downloaded_at: Timestamp


class PhoneCombos(Model):
    """One phone of the combos list."""

    model_config = ConfigDict(title="phones.combos/2")
    schema_: Literal["phones.combos/2"] = Field(alias="_schema")
    brand: Text = Field(description="as written in the list ('SAMSUNG', 'POCO')")
    model: Text = Field(description="as written in the list")
    gsmarena_slug: Slug | None = Field(None, description="the matching GSMArena device, if found")
    gsmarena_name: Text | None = None
    soc: Text | None = None
    capabilities: Capabilities | None = Field(None, description="absent when nothing is supported")
    operators: Operators | None = Field(None, description="absent when the list gives nothing")
    nr_fr2: Support | None = Field(None, description="5G mmWave")
    note: Text | None = None
    source: ComboSource
