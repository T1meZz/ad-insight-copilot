"""Business profiles: funnel, metrics, KPIs, guardrails, thresholds and windows as versioned data."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.business import formula as fx

Unit = Literal["currency", "ratio", "multiple", "count", "number"]
Direction = Literal["higher", "lower", "neutral"]


class MetricDefinition(BaseModel):
    metric_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,40}$")
    metric_name: str = Field(min_length=1, max_length=80)
    formula: str                          # over data fields, evaluated on summed values
    decomposition: str | None = None      # same metric written over other metrics; defines the graph edges
    unit: Unit = "ratio"
    direction_of_improvement: Direction = "higher"
    aggregation_method: Literal["ratio_of_sums", "sum", "sum_of_daily"] = "ratio_of_sums"
    anomaly_min_change: float = Field(default=0.15, gt=0, le=5)
    metric_definition_version: int = 1
    note: str | None = None

    @property
    def required_fields(self) -> list[str]:
        return fx.names(self.formula)

    @property
    def dependencies(self) -> list[str]:
        return fx.names(self.decomposition) if self.decomposition else []


class FunnelStage(BaseModel):
    field: str
    label: str


class Guardrail(BaseModel):
    metric_id: str
    max_relative_harm: float = Field(gt=0, le=1)  # tolerated deterioration


class Windows(BaseModel):
    baseline_days: int = Field(default=14, ge=3, le=90)
    observation_days: int = Field(default=14, ge=3, le=90)
    learning_days: int = Field(default=3, ge=0, le=14)
    conversion_lag_days: int = Field(default=3, ge=0, le=30)


class BusinessProfile(BaseModel):
    profile_key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    name: str = Field(min_length=1, max_length=120)
    business_type: str = Field(min_length=1, max_length=40)
    objective: str
    funnel: list[FunnelStage] = Field(min_length=2)
    metrics: list[MetricDefinition] = Field(min_length=1)
    primary_kpi: str
    guardrails: list[Guardrail] = []
    extra_fields: list[str] = []          # e.g. spend, revenue: inputs outside the funnel
    dimensions: list[str] = ["ad_group", "device", "audience", "geo"]
    windows: Windows = Windows()
    anomaly_alpha: float = Field(default=0.01, gt=0, le=0.2)
    min_business_lift: float = Field(default=0.03, ge=0, le=1)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    timezone: str = "UTC"
    attribution_window: str = "7d_click"

    @property
    def fields(self) -> list[str]:
        return list(dict.fromkeys([s.field for s in self.funnel] + self.extra_fields))

    def metric(self, mid: str) -> MetricDefinition:
        for m in self.metrics:
            if m.metric_id == mid:
                return m
        raise KeyError(mid)

    @model_validator(mode="after")
    def _check(self) -> "BusinessProfile":
        ids = [m.metric_id for m in self.metrics]
        if len(ids) != len(set(ids)):
            raise ValueError("Metric IDs must be unique.")
        if self.primary_kpi not in ids:
            raise ValueError(f"primary_kpi '{self.primary_kpi}' is not a defined metric.")
        if self.metric(self.primary_kpi).direction_of_improvement == "neutral":
            raise ValueError("The primary KPI needs a direction of improvement.")
        for m in self.metrics:
            bad = [f for f in m.required_fields if f not in self.fields]
            if bad:
                raise ValueError(f"{m.metric_id}: unknown fields {bad}.")
            miss = [d for d in m.dependencies if d not in ids]
            if miss:
                raise ValueError(f"{m.metric_id}: unknown metrics {miss} in decomposition.")
        for g in self.guardrails:
            if g.metric_id not in ids:
                raise ValueError(f"Guardrail '{g.metric_id}' is not a defined metric.")
        cycle = find_cycle({m.metric_id: m.dependencies for m in self.metrics})
        if cycle:
            raise ValueError("Circular metric dependency: " + " -> ".join(cycle))
        return self


def find_cycle(deps: dict[str, list[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    path: list[str] = []

    def visit(n: str) -> list[str] | None:
        if state.get(n) == 1:
            return path[path.index(n):] + [n]
        if state.get(n) == 2:
            return None
        state[n] = 1
        path.append(n)
        for d in deps.get(n, []):
            c = visit(d)
            if c:
                return c
        path.pop()
        state[n] = 2
        return None

    for k in deps:
        c = visit(k)
        if c:
            return c
    return None


def _m(mid: str, name: str, formula: str, unit: Unit = "ratio", better: Direction = "higher", dec: str | None = None, **kw: Any) -> MetricDefinition:
    return MetricDefinition(metric_id=mid, metric_name=name, formula=formula, unit=unit, direction_of_improvement=better, decomposition=dec, **kw)


_CPM = _m("cpm", "CPM", "1000 * spend / impressions", "currency", "lower")
_CTR = _m("ctr", "CTR", "clicks / impressions")
_CPC = _m("cpc", "CPC", "spend / clicks", "currency", "lower", "cpm / (1000 * ctr)")


def _stages(*pairs: tuple[str, str]) -> list[FunnelStage]:
    return [FunnelStage(field=f, label=l) for f, l in pairs]


PRESETS: dict[str, BusinessProfile] = {p.profile_key: p for p in [
    BusinessProfile(
        profile_key="ecommerce", name="E-commerce", business_type="ecommerce", objective="Profitable online sales",
        funnel=_stages(("impressions", "Impression"), ("clicks", "Click"), ("add_to_cart", "Add to cart"), ("orders", "Order"), ("conversions", "Payment")),
        extra_fields=["spend", "revenue"], primary_kpi="roas",
        metrics=[_CPM, _CTR, _CPC,
                 _m("atc_rate", "Add-to-cart rate", "add_to_cart / clicks"),
                 _m("order_rate", "Cart-to-order rate", "orders / add_to_cart"),
                 _m("payment_rate", "Order-to-payment rate", "conversions / orders"),
                 _m("cvr", "CVR", "conversions / clicks", dec="atc_rate * order_rate * payment_rate"),
                 _m("cpa", "CPA", "spend / conversions", "currency", "lower", "cpm / (1000 * ctr * cvr)"),
                 _m("aov", "AOV", "revenue / conversions", "currency"),
                 _m("gmv", "GMV", "revenue", "currency", "neutral", aggregation_method="sum"),
                 _m("roas", "ROAS", "revenue / spend", "multiple", dec="1000 * ctr * cvr * aov / cpm")],
        guardrails=[Guardrail(metric_id="cpa", max_relative_harm=0.10), Guardrail(metric_id="aov", max_relative_harm=0.10)]),
    BusinessProfile(
        profile_key="app_acquisition", name="Gaming / app acquisition", business_type="app_acquisition", objective="Paying, retained users",
        funnel=_stages(("impressions", "Impression"), ("clicks", "Click"), ("installs", "Install"), ("activations", "Activation"),
                       ("retained_d1", "D1 retained"), ("retained_d7", "D7 retained"), ("payers", "Paying user")),
        extra_fields=["spend", "revenue", "retained_d30"], primary_kpi="cost_per_activation",
        metrics=[_CPM, _CTR, _CPC,
                 _m("install_rate", "Install rate", "installs / clicks"),
                 _m("cpi", "CPI", "spend / installs", "currency", "lower", "cpm / (1000 * ctr * install_rate)"),
                 _m("activation_rate", "Activation rate", "activations / installs"),
                 _m("cost_per_activation", "Cost per activation", "spend / activations", "currency", "lower", "cpi / activation_rate"),
                 _m("d1_retention", "D1 retention", "retained_d1 / installs"), _m("d7_retention", "D7 retention", "retained_d7 / installs"),
                 _m("d30_retention", "D30 retention", "retained_d30 / installs"),
                 _m("paying_rate", "Paying user rate", "payers / installs"),
                 _m("ltv", "LTV (observed revenue per install)", "revenue / installs", "currency",
                    note="Revenue observed so far, not a lifetime forecast."),
                 _m("cac", "CAC (cost per paying user)", "spend / payers", "currency", "lower", "cpi / paying_rate")],
        guardrails=[Guardrail(metric_id="d1_retention", max_relative_harm=0.08), Guardrail(metric_id="cpi", max_relative_harm=0.15)]),
    BusinessProfile(
        profile_key="lead_generation", name="Lead generation", business_type="lead_generation", objective="Signed contracts from qualified leads",
        funnel=_stages(("impressions", "Impression"), ("clicks", "Click"), ("leads", "Lead"), ("qualified_leads", "Qualified lead"), ("contracts", "Contract")),
        extra_fields=["spend"], primary_kpi="cpql",
        metrics=[_CPM, _CTR, _CPC,
                 _m("lead_cvr", "Lead conversion rate", "leads / clicks"),
                 _m("cpl", "CPL", "spend / leads", "currency", "lower", "cpm / (1000 * ctr * lead_cvr)"),
                 _m("qualified_rate", "Qualified lead rate", "qualified_leads / leads"),
                 _m("cpql", "Cost per qualified lead", "spend / qualified_leads", "currency", "lower", "cpl / qualified_rate"),
                 _m("close_rate", "Close rate", "contracts / qualified_leads"),
                 _m("cac", "CAC", "spend / contracts", "currency", "lower", "cpl / (qualified_rate * close_rate)")],
        guardrails=[Guardrail(metric_id="qualified_rate", max_relative_harm=0.10), Guardrail(metric_id="cpl", max_relative_harm=0.15)]),
    BusinessProfile(
        profile_key="brand_awareness", name="Brand awareness", business_type="brand_awareness", objective="Attention at an efficient cost",
        funnel=_stages(("impressions", "Impression"), ("video_views", "Completed view"), ("engagements", "Engagement")),
        extra_fields=["spend", "reach", "lift_exposed_yes", "lift_exposed_n", "lift_control_yes", "lift_control_n"], primary_kpi="cpe",
        metrics=[_CPM,
                 _m("reach", "Reach (sum of daily reach)", "reach", "count", "neutral", aggregation_method="sum_of_daily",
                    note="Daily reach is not deduplicated across days."),
                 _m("frequency", "Frequency", "impressions / reach", "number", "neutral"),
                 _m("vtr", "VTR", "video_views / impressions"),
                 _m("engagement_rate", "Engagement rate", "engagements / impressions"),
                 _m("cpe", "Cost per engagement", "spend / engagements", "currency", "lower", "cpm / (1000 * engagement_rate)"),
                 _m("brand_lift", "Brand lift (survey)", "lift_exposed_yes / lift_exposed_n - lift_control_yes / lift_control_n",
                    note="Only from a survey with an unexposed control group. Never inferred from delivery metrics.")],
        guardrails=[Guardrail(metric_id="vtr", max_relative_harm=0.10), Guardrail(metric_id="cpm", max_relative_harm=0.15)]),
]}
