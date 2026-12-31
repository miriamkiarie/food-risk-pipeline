"""A simulated POWER server that returns the real CSV layout (header block, then rows)."""

from datetime import date, timedelta

import httpx
import numpy as np

HEADER = (
    "-BEGIN HEADER-\r\nNASA/POWER Source Native Resolution Daily Data \r\n"
    "Location: Regional \r\nThe value for missing source data that cannot be computed or is "
    "outside of the sources availability range: -999 \r\nparameter(s): \r\n"
    "PRECTOTCORR     MERRA-2 Precipitation Corrected (mm/day) \r\n-END HEADER-\r\n"
)


def csv_for(q: dict, drop_day: date | None = None, param: str = "PRECTOTCORR") -> str:
    la0, la1 = float(q["latitude-min"]), float(q["latitude-max"])
    lo0, lo1 = float(q["longitude-min"]), float(q["longitude-max"])
    s = date(int(q["start"][:4]), int(q["start"][4:6]), int(q["start"][6:]))
    e = date(int(q["end"][:4]), int(q["end"][4:6]), int(q["end"][6:]))
    lats = [x for x in np.arange(-90, 90.01, 0.5) if la0 <= x <= la1]
    lons = [round(x, 3) for x in np.arange(-180, 180.01, 0.625) if lo0 <= x <= lo1]
    lines = [f"LAT,LON,YEAR,DOY,{param}"]
    d = s
    while d <= e:
        if d != drop_day:
            doy = d.timetuple().tm_yday
            for la in lats:
                for lo in lons:
                    v = round(((la * 10 + lo * 3 + doy) % 17) / 10, 2)
                    v = -999 if (doy % 50 == 0 and la == lats[0]) else v
                    lines.append(f"{la},{lo},{d.year},{doy},{v}")
        d += timedelta(days=1)
    return HEADER + "\n".join(lines) + "\n"


class Server:
    """Records every request. Behaviour is scripted per test."""

    def __init__(self, statuses=None, max_deg=None, drop_day=None, error_for_year=None):
        self.requests = []
        self.statuses = list(statuses or [])  # consumed one per request, then 200
        self.max_deg, self.drop_day, self.error_for_year = max_deg, drop_day, error_for_year

    def __call__(self, request: httpx.Request) -> httpx.Response:
        q = dict(request.url.params)
        self.requests.append(q)
        if self.statuses:
            code = self.statuses.pop(0)
            if code != 200:
                headers = {"Retry-After": "7"} if code == 429 else {}
                return httpx.Response(code, text="busy", headers=headers)
        if self.max_deg is not None:
            span = max(
                float(q["latitude-max"]) - float(q["latitude-min"]),
                float(q["longitude-max"]) - float(q["longitude-min"]),
            )
            if span > self.max_deg:
                return httpx.Response(422, json={"messages": ["bounding box too large"]})
        if self.error_for_year and q["start"].startswith(str(self.error_for_year)):
            return httpx.Response(200, json={"messages": ["unavailable"]})
        return httpx.Response(200, text=csv_for(q, self.drop_day))

    @property
    def transport(self):
        return httpx.MockTransport(self)
