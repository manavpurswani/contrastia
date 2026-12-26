"""Argentine sources: BCRA, Bluelytics, DolarApi, datos.gob.ar (INDEC CPI).

Rates are kept as separate subjects, never blended:
  AR:USD_WHOLESALE      official wholesale reference (BCRA Com. A 3500); DolarApi "mayorista" too
  AR:USD_RETAIL_AVG     BCRA retail average seller rate
  AR:USD_RETAIL_OFFICIAL bank retail rate (Bluelytics: Banco Nación; DolarApi "oficial", source not stated)
  AR:USD_BLUE           informal market (Bluelytics median of quote sites; DolarApi)
  AR:USD_MEP / AR:USD_CCL  dollars bought through securities (DolarApi "bolsa", "contadoconliqui")
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..provenance import Record, Status
from ..sanity import check_quote, check_series
from .base import Connector, ShapeError

BA = ZoneInfo("America/Argentina/Buenos_Aires")

BCRA_VARIABLES: dict[int, tuple[str, str]] = {
    5: ("AR:USD_WHOLESALE", "ARS per USD"),
    4: ("AR:USD_RETAIL_AVG", "ARS per USD"),
    27: ("AR:INFLATION_MOM", "%"),
    28: ("AR:INFLATION_YOY", "%"),
    29: ("AR:INFLATION_EXPECTED_12M", "%"),
    1: ("AR:RESERVES", "USD millions"),
    7: ("AR:BADLAR", "% nominal annual"),
    44: ("AR:TAMAR", "% nominal annual"),
}
BCRA_BY_SUBJECT = {v[0]: k for k, v in BCRA_VARIABLES.items()}


class BcraConnector(Connector):
    id = "bcra"
    BASE = "https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias"

    def fetch_raw(self, subject: str, start: str | None = None, **_) -> tuple[str, bytes]:
        var = BCRA_BY_SUBJECT.get(subject)
        if var is None:
            raise ShapeError(f"unknown BCRA subject {subject}")
        start = start or (date.today() - timedelta(days=3 * 365)).isoformat()
        end = date.today().isoformat()
        url = f"{self.BASE}/{var}"
        params = {"desde": start, "hasta": end, "limit": "3000"}
        body = self.get(url, params=params)
        return f"{url}?desde={start}&hasta={end}&limit=3000", body

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        data = self.load_json(body)
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list) or not results or "detalle" not in results[0]:
            raise ShapeError("no 'results[0].detalle' in BCRA response")
        var = BCRA_BY_SUBJECT[subject]
        unit = BCRA_VARIABLES[var][1]
        recs = []
        for row in results[0]["detalle"]:
            if "fecha" not in row or "valor" not in row:
                raise ShapeError("BCRA row without fecha or valor")
            recs.append(
                Record(
                    subject=subject,
                    field="value",
                    period=row["fecha"][:10],
                    value=None if row["valor"] is None else float(row["valor"]),
                    unit=unit,
                    provider=self.id,
                    connector=self.connector_name,
                    request=request,
                    retrieved_at=retrieved_at,
                    known_at=retrieved_at,
                    raw_ref=raw_ref,
                    note=f"BCRA variable {var}",
                )
            )
        kind = "rate" if unit.startswith("%") else "level"
        return check_series(recs, kind)


class BluelyticsConnector(Connector):
    id = "bluelytics"
    URL = "https://api.bluelytics.com.ar/v2/evolution.json"

    def fetch_raw(self, subject: str = "AR:USD_BLUE", days: int = 1500, **_) -> tuple[str, bytes]:
        body = self.get(self.URL, params={"days": str(days)})
        return f"{self.URL}?days={days}", body

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        data = self.load_json(body)
        if not isinstance(data, list):
            raise ShapeError("evolution.json is not a list")
        names = {"Blue": ("AR:USD_BLUE", "median of public quote sites"), "Oficial": ("AR:USD_RETAIL_OFFICIAL", "Banco Nación retail rate, as Bluelytics reports it")}
        recs: list[Record] = []
        for row in data:
            if not {"date", "source", "value_buy", "value_sell"} <= set(row):
                raise ShapeError("row missing date/source/value_buy/value_sell")
            if row["source"] not in names:
                continue
            subj, note = names[row["source"]]
            pair = []
            for fld in ("buy", "sell"):
                pair.append(
                    Record(
                        subject=subj,
                        field=fld,
                        period=row["date"],
                        value=float(row[f"value_{fld}"]),
                        unit="ARS per USD",
                        provider=self.id,
                        connector=self.connector_name,
                        request=request,
                        retrieved_at=retrieved_at,
                        known_at=retrieved_at,
                        raw_ref=raw_ref,
                        note=note,
                    )
                )
            recs.extend(check_quote(*pair))
        if not recs:
            raise ShapeError("no Blue or Oficial rows")
        return recs


class DolarApiConnector(Connector):
    id = "dolarapi"
    URL = "https://dolarapi.com/v1/dolares"
    CASAS = {
        "blue": "AR:USD_BLUE",
        "oficial": "AR:USD_RETAIL_OFFICIAL",
        "bolsa": "AR:USD_MEP",
        "contadoconliqui": "AR:USD_CCL",
        "mayorista": "AR:USD_WHOLESALE",
        "tarjeta": "AR:USD_CARD",
        "cripto": "AR:USD_CRYPTO",
    }

    def fetch_raw(self, subject: str = "AR:USD_ALL", **_) -> tuple[str, bytes]:
        return self.URL, self.get(self.URL)

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        data = self.load_json(body)
        if not isinstance(data, list):
            raise ShapeError("/v1/dolares is not a list")
        recs: list[Record] = []
        for row in data:
            if not {"casa", "compra", "venta", "fechaActualizacion"} <= set(row):
                raise ShapeError("quote missing casa/compra/venta/fechaActualizacion")
            subj = self.CASAS.get(row["casa"])
            if not subj:
                continue
            updated = datetime.fromisoformat(row["fechaActualizacion"].replace("Z", "+00:00"))
            period = updated.astimezone(BA).date().isoformat()
            pair = []
            for fld, key in (("buy", "compra"), ("sell", "venta")):
                v = row.get(key)
                pair.append(
                    Record(
                        subject=subj,
                        field=fld,
                        period=period,
                        value=None if v is None else float(v),
                        unit="ARS per USD",
                        provider=self.id,
                        connector=self.connector_name,
                        request=request,
                        retrieved_at=retrieved_at,
                        known_at=retrieved_at,
                        raw_ref=raw_ref,
                        note=f"DolarApi '{row['casa']}', updated {row['fechaActualizacion']}",
                        status=Status.MISSING if v is None else Status.FRESH,
                    )
                )
            recs.extend(check_quote(*pair))
        return recs


class DatosGobArConnector(Connector):
    id = "datosgobar"
    URL = "https://apis.datos.gob.ar/series/api/series/"
    SERIES = {"AR:CPI": "148.3_INIVELNAL_DICI_M_26"}

    def fetch_raw(self, subject: str = "AR:CPI", **_) -> tuple[str, bytes]:
        sid = self.SERIES[subject]
        params = {"ids": sid, "metadata": "full", "limit": "1000", "format": "json"}
        body = self.get(self.URL, params=params)
        return f"{self.URL}?ids={sid}&metadata=full&limit=1000&format=json", body

    def parse(self, subject, body, request, retrieved_at, raw_ref):
        data = self.load_json(body)
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ShapeError("no 'data' array")
        license_ = None
        try:
            meta = data["meta"][1]
            license_ = meta.get("dataset", {}).get("license") or meta.get("distribution", {}).get("license")
            source = meta.get("dataset", {}).get("source")
        except (KeyError, IndexError, TypeError):
            source = None
        note = f"INDEC CPI, base Dec 2016 = 100; licence reported: {license_ or 'not stated'}" + (f"; source {source}" if source else "")
        recs = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 2:
                raise ShapeError("row is not [date, value]")
            recs.append(
                Record(
                    subject=subject,
                    field="value",
                    period=str(row[0])[:10],
                    value=None if row[1] is None else float(row[1]),
                    unit="index (Dec 2016 = 100)",
                    provider=self.id,
                    connector=self.connector_name,
                    request=request,
                    retrieved_at=retrieved_at,
                    known_at=retrieved_at,
                    raw_ref=raw_ref,
                    note=note,
                )
            )
        self.store.kv_set(f"meta:{subject}", {"license": license_, "source": source})
        return check_series(recs, "level")
