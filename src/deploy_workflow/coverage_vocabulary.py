"""One vocabulary for Coverage: field ids, their aliases, units, row paths, supply and period ids.

Standard library only. The saved-screen codec (`from_v1`/`to_v1`), the field resolver, the row
reader and the two period-id grammars live here so that the screen store, the query engine and
the export agree on one spelling of every field and period.

`supply` says whether live rows carry the field: `live`; `gated:<Tn>`, `gated:W-02` or
`gated:PR-3A` (named work that makes it live); or `not_supplied:<reason>` (it is never supplied).
Each task flips only its own `gated:Tn` entries to `live`, in the commit that makes live rows
carry the value.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

LEGACY = "legacy:"
BOTH_MODES = ("issuers", "instruments")
INSTRUMENTS = ("instruments",)
NUMBER, INTEGER, STRING, DATE, FLAG = "number", "integer", "string", "date", "flag"
LIVE = "live"
DURABLE_TRANCHE_PREFIXES = {"figi": "figi", "bloomberg_id": "bbg"}


class UnknownField(ValueError):
    """A field id that names nothing in the vocabulary; the text is the value as sent."""


class UnknownPeriod(ValueError):
    """A period id in neither grammar of section 3.3; the text is the value as sent."""


@dataclass(frozen=True)
class FieldSpec:
    id: str
    kind: str
    unit: str | None = None
    display_places: int | None = None
    source: str = ""
    row_path: str = ""  # "" = on the row itself; else the mapping on the row that holds it
    row_keys: tuple[str, ...] = ()  # the key live rows carry first, then the keys accepted on read
    periodic: bool = False
    aliases: tuple[str, ...] = ()
    v1_filter: str | None = None
    v1_column: str | None = (
        None  # the stored column id, e.g. "fact:cp-1/coverage-data/net-leverage"
    )
    v1_same_measure: str | None = None
    v1_basis: str | None = None  # the stored rating basis, e.g. "composite"
    modes: tuple[str, ...] = BOTH_MODES
    export: bool = True
    tranche_bound: bool = False
    supply: str = LIVE


def _spec(field: str, kind: str, unit: str | None = None, **rest: Any) -> FieldSpec:
    return FieldSpec(field, kind, unit, **rest)


def _build() -> tuple[FieldSpec, ...]:
    out: list[FieldSpec] = []
    add = out.append

    # Identity.
    add(_spec("issuer.key", STRING, source="run", row_keys=("issuerKey", "key"), export=False))
    for name in ("key", "identity"):
        add(
            _spec(
                f"tranche.{name}",
                STRING,
                source="rv_book",
                row_keys=(name,),
                modes=INSTRUMENTS,
                export=False,
            )
        )
    # Run and issuer text.
    add(_spec("issuer.name", STRING, source="run", row_keys=("name",)))
    add(_spec("run.state", STRING, source="run", row_keys=("runState",), v1_filter="state"))
    add(_spec("run.sector", STRING, source="run", row_keys=("runSector",), v1_filter="sector"))
    add(_spec("run.pathway", STRING, source="run", row_keys=("pathway",), v1_filter="pathway"))
    add(_spec("currency", STRING, source="run", row_keys=("currency",)))
    for name, key in (
        ("clearance.status", "clearanceStatus"),
        ("posture.status", "postureStatus"),
        ("qualitative.text", "qualitativeText"),
    ):
        add(_spec(name, STRING, source="run", row_keys=(key,)))
    # Ratings, maturity, asset class (tranche-bound).
    add(
        _spec(
            "rating.rank",
            INTEGER,
            "rank",
            source="rv_book",
            row_keys=("ratingRank",),
            tranche_bound=True,
        )
    )
    add(
        _spec(
            "rating.bucket",
            STRING,
            source="rv_book",
            row_keys=("ratingBucket",),
            v1_filter="rating",
            v1_basis="composite",
            tranche_bound=True,
        )
    )
    add(
        _spec(
            "rating.outlook_watch",
            STRING,
            source="run and rv_book",
            row_keys=("ratingOutlookWatch",),
            tranche_bound=True,
        )
    )
    for agency, key in (("moodys", "ratingMoodys"), ("sp", "ratingSp"), ("fitch", "ratingFitch")):
        add(
            _spec(
                f"rating.{agency}",
                STRING,
                source="rv_book",
                row_keys=(key,),
                v1_basis=agency,
                tranche_bound=True,
                supply="gated:T4",
            )
        )
    add(
        _spec(
            "maturity",
            DATE,
            source="rv_book",
            row_keys=("maturity",),
            tranche_bound=True,
            supply="gated:T4",
        )
    )
    add(
        _spec(
            "asset_class",
            STRING,
            source="rv_book",
            row_keys=("assetClass",),
            tranche_bound=True,
            supply="gated:T4",
        )
    )
    add(
        _spec(
            "trend.direction",
            STRING,
            source="signal",
            row_keys=("trendDirection",),
            supply="gated:PR-3A",
        )
    )
    # CP-1 ratios.
    for name in _CP1_PERCENT_RATIOS:
        add(
            _spec(
                f"cp1.ratio.{name}",
                NUMBER,
                "%",
                display_places=2,
                source="cp1",
                row_path="cp1.ratio",
                row_keys=(name,),
                periodic=True,
            )
        )
    for short, stated, other, v1, same in (
        (
            "net_lev",
            "net_debt_to_ebitda",
            "net_leverage",
            "net-leverage",
            "leverage/net-debt-ebitda",
        ),
        (
            "gross_lev",
            "total_debt_to_ebitda",
            "gross_leverage",
            "gross-leverage",
            "leverage/total-debt-ebitda",
        ),
        (
            "int_cov",
            "ebitda_to_cash_interest",
            "interest_cover",
            "interest-cover",
            "interest-cover/ebitda-cash-interest",
        ),
    ):
        add(
            _spec(
                f"cp1.ratio.{short}",
                NUMBER,
                "x",
                display_places=2,
                source="cp1 (stated only)",
                row_path="cp1.ratio",
                row_keys=(stated, short, other),
                periodic=True,
                aliases=(f"cp1.ratio.{stated}", f"cp1.ratio.{other}"),
                v1_column=f"fact:cp-1/coverage-data/{v1}",
                v1_same_measure=f"cp-1/{same}",
            )
        )
    for factor in _CP2_FACTORS:
        add(
            _spec(
                f"cp2.factor.{factor}",
                INTEGER,
                "level",
                source="cp2",
                row_path="factors",
                row_keys=(factor,),
            )
        )
    # Taxonomy.
    for name, keys, filter_id in (
        ("l1", ("l1",), "sectorL1"),
        ("l2", ("l2",), "sectorL2"),
        ("l3", ("l3",), None),
        ("subGroup", ("sub_group", "subGroup"), None),
        ("deskGroup", ("desk_group", "deskGroup"), None),
    ):
        add(
            _spec(
                f"taxonomy.{name}",
                STRING,
                source="taxonomy",
                row_path="taxonomy",
                row_keys=keys,
                v1_filter=filter_id,
                # today's spelling (the row key) keeps working beside the camel-case id
                aliases=(f"taxonomy.{keys[0]}",) if keys[0] != name else (),
            )
        )
    _add_rv(add)
    for name in ("report", "forecast", "covenants", "market", "signal", "creditAssessment"):
        add(
            _spec(
                f"completeness.{name}",
                FLAG,
                source="completeness",
                row_path="completeness",
                row_keys=(name,),
            )
        )
    add(
        _spec(
            "completeness.signal_7d",
            FLAG,
            source="completeness",
            row_path="completeness",
            row_keys=("signal_7d",),
            v1_filter="news7d",
            supply="gated:T4",
        )
    )
    # Gated and computed fields.
    for name, unit in (("headroom_x", "x"), ("headroom_pct", "%")):
        add(_spec(f"covenant.{name}", NUMBER, unit, source="covenants"))
    add(
        _spec(
            "rec.credit_score",
            INTEGER,
            source="recommendation",
            row_keys=("creditScore",),
            supply="gated:T11",
        )
    )
    add(
        _spec(
            "rec.valuation_score",
            INTEGER,
            source="recommendation",
            row_keys=("valuationScore",),
            supply="gated:W-02",
        )
    )
    add(
        _spec(
            "rec.final",
            STRING,
            source="recommendation",
            row_keys=("finalRecommendation",),
            supply="gated:W-02",
        )
    )
    add(_spec("portfolio.weight", NUMBER, "%", source="portfolio", supply="gated:T7"))
    add(
        _spec(
            "rv.bid_ask",
            NUMBER,
            "pts",
            display_places=2,
            source="computed",
            tranche_bound=True,
            supply="gated:T9",
        )
    )
    for measure in _BENCH_MEASURES:
        add(
            _spec(
                f"bench.{measure}",
                NUMBER,
                "bps",
                display_places=1,
                source="computed",
                tranche_bound=True,
                supply="gated:T9",
            )
        )
    for measure in ("mid_3y_dm", "oas", "z_spread", "mid_ytm", "bid"):
        add(
            _spec(
                f"hist.as_of_{measure}",
                NUMBER,
                _RV_UNITS[measure],
                display_places=1 if _RV_UNITS[measure] == "bps" else 2,
                source="computed",
                tranche_bound=True,
                supply="gated:T10",
            )
        )
    add(
        _spec(
            f"{LEGACY}spread",
            STRING,
            source="v1",
            aliases=(f"{LEGACY}mkt:spread",),
            supply=(
                "not_supplied:the RV book states OAS and Z-Spread separately and v1 spread "
                "never carried a value"
            ),
        )
    )
    return tuple(out)


_CP1_PERCENT_RATIOS = (
    "gross_margin",
    "ebit_margin",
    "ebitda_margin",
    "net_margin",
    "sga_pct",
    "rd_pct",
    "capex_pct",
    "fcf_margin",
    "fcf_conversion",
    "revenue_growth",
    "debt_to_cap",
)
_CP2_FACTORS = (
    "Scale",
    "Market position",
    "Regulatory exposure",
    "Technology",
    "Barriers to entry",
    "Leverage",
    "Free cash flow",
    "Liquidity",
    "Rating trend",
    "Geographic diversification",
    "Product diversification",
    "Market share",
    "Customer concentration",
    "Market access",
    "Maturity profile",
    "Interest cover",
    "Financial policy",
)
_BENCH_MEASURES = ("mid_3y_dm", "oas", "z_spread", "mid_ytm", "ytw")
_RV_UNITS = {
    "bid": "pts",
    "ask": "pts",
    "mid_3y_dm": "bps",
    "oas": "bps",
    "z_spread": "bps",
    "mid_ytm": "%",
    "ytw": "%",
}
_SPANS = ("1D", "1W", "1M", "3M", "6M", "1YR", "YTD")
# The text headers of `rv_book._ROW_COLUMNS` (a number or a field of its own is listed elsewhere).
_RV_TEXT_HEADERS = (
    "Company",
    "Borrower Name",
    "Core Business Description",
    "Sub-Sector",
    "Sub-Group",
    "Public/Private",
    "Loan Type",
    "Ranking",
    "Rating",
    "Maturity",
    "BICS_LEVEL_1_SECTOR_NAME",
    "BICS_LEVEL_2_INDUSTRY_GROUP_NAME",
    "Currency",
    "Composite Rating",
    "Group",
    "Industry",
    "Sector",
    "Desk Group",
    "Asset Class",
    "Next Call Date",
    "Base Rate",
    "Moody's Bucket",
    "BBG Key",
    "Loan Name",
    "Sponsor",
    "Domiciled",
    "Issue Date",
)
# The desk sheet's own relative-value columns: Instruments mode only, never an operand.
DESK_RV_FIELDS = ("rv.Peer 3Y DM", "rv.DM vs Peer", "rv.Peer Basis", "rv.RV Signal")


def _add_rv(add: Callable[[FieldSpec], None]) -> None:
    def rv(
        name: str, kind: str, unit: str | None = None, keys: tuple[str, ...] = (), **rest: Any
    ) -> None:
        add(
            _spec(
                f"rv.{name}",
                kind,
                unit,
                source="rv_book",
                row_path="rv",
                row_keys=keys or (name,),
                tranche_bound=True,
                **rest,
            )
        )

    rv("bid", NUMBER, "pts")
    rv("ask", NUMBER, "pts")
    rv("Mid", NUMBER, "pts")
    rv("mid_3y_dm", NUMBER, "bps", display_places=1, v1_column="mkt:dm")
    rv("oas", NUMBER, "bps", display_places=1)
    rv(
        "z_spread",
        NUMBER,
        "bps",
        ("z_spread", "zSpread"),
        display_places=1,
        aliases=("rv.zSpread",),
    )
    rv("mid_ytm", NUMBER, "%", v1_column="mkt:yield")
    rv("ytw", NUMBER, "%")
    for span in _SPANS:
        rv(f"Δ{span}", NUMBER, "pts")
    rv("Size", NUMBER, "money", ("Size", "size"), aliases=("rv.size",))
    rv("Margin", NUMBER)
    rv("Coupon", NUMBER)
    rv("OID", NUMBER)
    rv("quoteDate", DATE, None, ("quoteDate", "quote_date"), aliases=("rv.quote_date",))
    for header in _RV_TEXT_HEADERS:
        kind = DATE if header in ("Maturity", "Next Call Date", "Issue Date") else STRING
        rv(header, kind, aliases=(f"rv.{header.lower()}",))
    for header in ("Bloomberg", "FIGI"):
        rv(
            header,
            STRING,
            None,
            (header, header.lower()),
            aliases=(f"rv.{header.lower()}",),
            modes=INSTRUMENTS,
        )
    for name in (f[3:] for f in DESK_RV_FIELDS):
        rv(
            name,
            NUMBER if "DM" in name else STRING,
            "bps" if "DM" in name else None,
            aliases=(f"rv.{name.lower()}",),
            modes=INSTRUMENTS,
        )
    rv("tenor_bucket", STRING, v1_filter="tenor", supply="gated:T4")
    rv("maturity_year", INTEGER)
    rv("seniority_group", STRING, supply="gated:T4")


def _indexes(
    specs: tuple[FieldSpec, ...],
) -> tuple[dict[str, FieldSpec], dict[str, FieldSpec]]:
    """Id and alias -> spec, and registered legacy id -> spec; a duplicate in either raises."""
    index: dict[str, FieldSpec] = {}
    legacy: dict[str, FieldSpec] = {}
    for spec in specs:
        for name in (spec.id, *spec.aliases):
            if name in index:
                raise RuntimeError(f"coverage_vocabulary: duplicate id {name!r}")
            index[name] = spec
        # v1 field ids and the older chart ids that carry the same measure: many-to-one.
        column = spec.v1_column.partition(":")[2] if spec.v1_column else None
        same = spec.v1_same_measure
        # The column form of an older chart id is `fact:<id>`; a codec id's column form is the
        # codec's, so only the same-measure ids gain one here.
        for old in (column, same, f"fact:{same}" if same else None):
            if old is None:
                continue
            if old in legacy:
                raise RuntimeError(f"coverage_vocabulary: duplicate legacy id {old!r}")
            legacy[old] = spec
    return index, legacy


_FIELDS = _build()
_INDEX, _LEGACY_INDEX = _indexes(_FIELDS)
# The stored-screen codec: exactly the five ids of the screen store, plain and column forms.
_TO_V2 = {s.v1_column.partition(":")[2]: s.id for s in _FIELDS if s.v1_column}
_TO_V2_COLUMN = {s.v1_column: s.id for s in _FIELDS if s.v1_column}
_TO_V1 = {v2: v1 for v1, v2 in _TO_V2.items()}
_TO_V1_COLUMN = {v2: v1 for v1, v2 in _TO_V2_COLUMN.items()}
_RATIO_PREFIX = "cp1.ratio."


def fields() -> tuple[FieldSpec, ...]:
    return _FIELDS


def resolve(field: str) -> FieldSpec:
    """The spec for a canonical id, an alias or `legacy:<registered v1 id>`."""
    if not isinstance(field, str):
        raise UnknownField(str(field))
    spec = _INDEX.get(field)
    if spec is None and field.startswith(LEGACY):
        spec = _LEGACY_INDEX.get(field.removeprefix(LEGACY))
    if spec is None:
        raise UnknownField(field)
    return spec


def resolve_metric(name: str) -> FieldSpec:
    """As `resolve`, with a bare name read as `cp1.ratio.<name>`; only a CP-1 ratio is accepted."""
    if not isinstance(name, str):
        raise UnknownField(str(name))
    spec: FieldSpec | None
    try:
        spec = resolve(name)
    except UnknownField:
        spec = None if "." in name else _INDEX.get(_RATIO_PREFIX + name)
    if spec is None or not spec.id.startswith(_RATIO_PREFIX):
        raise UnknownField(name)
    return spec


def from_v1(field: str, *, column: bool = False) -> str:
    """A stored v1 field (or column) id as its v2 id; anything else is escaped with `legacy:`."""
    return (_TO_V2_COLUMN if column else _TO_V2).get(field, LEGACY + field)


def to_v1(field: str, *, column: bool = False) -> str:
    """The exact inverse of `from_v1`.

    A `legacy:` id is returned as written, unchecked: a caller that must refuse bad text
    validates it itself (as `screens_v2._legacy_field` does). Any other id is returned only if it
    is one of the five stored ids; a v2 id outside them has no v1 spelling and raises
    `UnknownField`, so a caller never gets a field id of the other family back by accident.
    """
    if field.startswith(LEGACY):
        return field.removeprefix(LEGACY)
    old = (_TO_V1_COLUMN if column else _TO_V1).get(field)
    if old is None:
        raise UnknownField(field)
    return old


# --- period ids (section 3.3) ---------------------------------------------------------------

# Stored id kind -> engine key kind. `YTD`, `PYTD` and `PF` are in neither grammar.
_KINDS = {"FY": "FY", "LTM": "LTM", "Q": "FQ", "H": "H", "9M": "9M"}
_ENGINE_KINDS = {engine: stored for stored, engine in _KINDS.items()}
_STORED = re.compile(r"(FY|LTM|Q|H|9M)/([0-9]{4})-Q([1-4])", re.ASCII)
_ENGINE = re.compile(r"(FY|LTM|FQ|H|9M):([0-9]{4})-Q([1-4])", re.ASCII)


def _parts(text: str) -> tuple[str, str, str]:
    if not isinstance(text, str):
        raise UnknownPeriod(str(text))
    for pattern, kinds in ((_STORED, None), (_ENGINE, _ENGINE_KINDS)):
        if (found := pattern.fullmatch(text)) is not None:
            kind, year, quarter = found.groups()
            return (kinds[kind] if kinds else kind), year, quarter
    raise UnknownPeriod(text)


def period_key(text: str) -> str:
    """An id of either grammar as the engine key (`FY:2024-Q4`, `FQ:2024-Q3`)."""
    kind, year, quarter = _parts(text)
    return f"{_KINDS[kind]}:{year}-Q{quarter}"


def group_id(text: str) -> str:
    """An id of either grammar as the stored id (`FY/2024-Q4`, `Q/2024-Q3`)."""
    kind, year, quarter = _parts(text)
    return f"{kind}/{year}-Q{quarter}"


# --- rows ---------------------------------------------------------------------------------------


def _first(data: object, keys: tuple[str, ...]) -> object:
    """The value under the first of `keys` the mapping carries (present, even if None)."""
    if type(data) is dict or isinstance(data, Mapping):
        for key in keys:
            if key in data:
                return data[key]
    return None


def _ratio_data(row: Mapping[str, Any], period: object) -> object:
    ratios = row.get("ratios")  # a non-mapping `ratios` is absent, not an error
    if isinstance(ratios, Mapping) and period in ratios:
        return ratios[period]
    cp1 = row.get("cp1")
    if not isinstance(cp1, Mapping):
        return None
    if period in (None, ""):
        return cp1.get("ratio")
    periods = cp1.get("ratios")
    return periods.get(period) if isinstance(periods, Mapping) else None


def row_record(
    row: Mapping[str, Any], spec: FieldSpec, period: object, *, instruments: bool = False
) -> object | None:
    """The value (or record) a row carries for `spec`, on the paths the query engine reads.

    `period` is an engine key (`period_key`) or empty; the caller normalises it. With
    `instruments`, the row is a tranche row: its own `key` is the tranche's, so `issuer.key` reads
    `issuerKey` alone and is None when the row has none.

    A periodic field reads `ratios[period]`, else `cp1.ratio` (latest) or `cp1.ratios[period]`. A
    field with a row path reads that mapping under `spec.row_keys` in order; a row's own dotted
    key (`rv.quote_date`) wins for the latest period. Fields computed per query or per tranche
    (`bench.*`, `hist.*`, `portfolio.weight`, `rv.bid_ask`) are not on rows: None.

    The engine's older fallback to `row[group][key]` for a field without a registered row path is
    retired on purpose: an id that is not in the vocabulary raises `UnknownField` before any row is
    read.
    """
    if not spec.row_keys:
        return None
    if instruments and spec.id == "issuer.key":
        return row.get("issuerKey")
    if spec.periodic:
        nested = _first(_ratio_data(row, period), spec.row_keys)
        if period not in (None, ""):
            return nested
    elif not spec.row_path:
        return _first(row, spec.row_keys)
    else:
        nested = _first(row.get(spec.row_path), spec.row_keys)
    for name in (spec.id, *spec.aliases):
        if name in row:
            own: object = row[name]
            return own
    return nested
