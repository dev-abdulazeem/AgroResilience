"""
Small client for NASA AppEEARS (https://appeears.earthdatacloud.nasa.gov).

AppEEARS works like ordering food:
  1. log in with your Earthdata account (get a token)
  2. submit a "task" (which satellite layer, which point, which dates)
  3. wait while NASA prepares it (status: pending -> queued -> processing -> done)
     NASA emails you when it is ready. This can take MINUTES OR HOURS.
  4. download the results file (a CSV table)

Nothing here ever logs or prints your password or token.
"""
import asyncio
import csv
import io
import logging
from datetime import date

import httpx

BASE = "https://appeears.earthdatacloud.nasa.gov/api"
logger = logging.getLogger(__name__)

_WAITING = {"pending", "queued", "processing"}


class AppEEARSError(RuntimeError):
    """A problem talking to AppEEARS. The message is safe to show (no secrets)."""


class AppEEARSClient:
    def __init__(
        self,
        username: str,
        password: str,
        *,
        poll_seconds: float = 10.0,
        max_wait_seconds: float = 600.0,
        transport: httpx.AsyncBaseTransport | None = None,  # only used by tests
    ):
        self._username = username
        self._password = password
        self._poll = poll_seconds
        self._max_wait = max_wait_seconds
        self._transport = transport

    def _http(self) -> httpx.AsyncClient:
        # follow_redirects: result files are served from NASA's cloud storage.
        # httpx drops the Authorization header when a redirect leaves the AppEEARS site.
        return httpx.AsyncClient(timeout=60, follow_redirects=True, transport=self._transport)

    @staticmethod
    def _check(resp: httpx.Response, what: str) -> None:
        if resp.status_code >= 400:
            raise AppEEARSError(f"AppEEARS {what} failed (HTTP {resp.status_code}): {resp.text[:200]}")

    async def _login(self, http: httpx.AsyncClient) -> dict:
        resp = await http.post(f"{BASE}/login", auth=(self._username, self._password))
        if resp.status_code == 401:
            raise AppEEARSError(
                "Earthdata login was rejected (check EARTHDATA_USERNAME and EARTHDATA_PASSWORD in .env)"
            )
        self._check(resp, "login")
        return {"Authorization": f"Bearer {resp.json()['token']}"}

    async def _download_results(self, http: httpx.AsyncClient, head: dict, task_id: str) -> list[dict]:
        """Download the results table of a finished task as a list of dict rows."""
        resp = await http.get(f"{BASE}/bundle/{task_id}", headers=head)
        self._check(resp, "bundle listing")
        files = resp.json().get("files", [])
        results = [f for f in files if f.get("file_type") == "csv" and "results" in f.get("file_name", "")]
        if not results:
            raise AppEEARSError("AppEEARS finished but returned no results table")

        resp = await http.get(f"{BASE}/bundle/{task_id}/{results[0]['file_id']}", headers=head)
        self._check(resp, "results download")
        return list(csv.DictReader(io.StringIO(resp.text)))

    async def layer_names(self, product: str) -> list[str]:
        """Names of the layers inside a product, e.g. MOD13Q1.061 -> ['_250m_16_days_NDVI', ...]."""
        async with self._http() as http:
            head = await self._login(http)
            resp = await http.get(f"{BASE}/product/{product}", headers=head)
            self._check(resp, f"product lookup for {product}")
            data = resp.json()
        if isinstance(data, dict):
            return list(data.keys())
        return [item.get("Layer") for item in data if isinstance(item, dict) and item.get("Layer")]

    async def list_tasks(self) -> list[dict]:
        """Your recent AppEEARS requests (task_id, task_name, status, ...)."""
        async with self._http() as http:
            head = await self._login(http)
            resp = await http.get(f"{BASE}/task", headers=head)
            self._check(resp, "task list")
            data = resp.json()
        return data if isinstance(data, list) else []

    async def task_rows(self, task_id: str) -> list[dict]:
        """Collect the results of a request that is already finished (e.g. you got NASA's email)."""
        async with self._http() as http:
            head = await self._login(http)
            resp = await http.get(f"{BASE}/task/{task_id}", headers=head)
            self._check(resp, "task status")
            status = str(resp.json().get("status", "")).lower()
            if status != "done":
                raise AppEEARSError(f"That AppEEARS request is not finished yet (status: {status})")
            return await self._download_results(http, head, task_id)

    async def point_rows(
        self,
        *,
        name: str,
        lat: float,
        lng: float,
        product: str,
        layers: list[str],
        start: date,
        end: date,
        on_status=None,
        on_task_id=None,
    ) -> list[dict]:
        """Run one point request, wait for it, and return the result table as dict rows."""
        task = {
            "task_type": "point",
            "task_name": name,
            "params": {
                "dates": [{"startDate": start.strftime("%m-%d-%Y"), "endDate": end.strftime("%m-%d-%Y")}],
                "layers": [{"product": product, "layer": layer} for layer in layers],
                "coordinates": [{"latitude": lat, "longitude": lng, "id": "farm"}],
            },
        }
        async with self._http() as http:
            head = await self._login(http)

            resp = await http.post(f"{BASE}/task", json=task, headers=head)
            self._check(resp, "task submit")
            task_id = resp.json()["task_id"]
            logger.info("AppEEARS task %s submitted (%s)", task_id, name)
            if on_task_id:
                on_task_id(task_id)

            waited = 0.0
            while True:
                resp = await http.get(f"{BASE}/task/{task_id}", headers=head)
                self._check(resp, "task status")
                status = str(resp.json().get("status", "")).lower()
                if on_status:
                    on_status(status)
                if status == "done":
                    break
                if status not in _WAITING:
                    raise AppEEARSError(f"AppEEARS task ended with status '{status}'")
                if waited >= self._max_wait:
                    raise AppEEARSError(f"AppEEARS took longer than {int(self._max_wait)} s to prepare the data")
                await asyncio.sleep(self._poll)
                waited += self._poll

            return await self._download_results(http, head, task_id)