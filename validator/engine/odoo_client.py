"""
Live Odoo XML-RPC connector.

Used only when mode='live'. If credentials are not provided or the
connection fails, the caller should surface a clear error rather than
fall through silently.
"""
import xmlrpc.client
import pandas as pd


class OdooConnector:
    def __init__(self, url: str, db: str, username: str, password: str):
        self.url = url.rstrip("/")
        self.db = db
        self.username = username
        self.password = password
        self._uid = None
        self._models = None

    def authenticate(self) -> int:
        common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common", allow_none=True)
        uid = common.authenticate(self.db, self.username, self.password, {})
        if not uid:
            raise RuntimeError("Odoo authentication failed — check credentials.")
        self._uid = uid
        self._models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object", allow_none=True)
        return uid

    def search_read(self, model: str, domain: list, fields: list, limit: int = 0) -> pd.DataFrame:
        if self._uid is None:
            self.authenticate()
        kwargs = {"fields": fields}
        if limit:
            kwargs["limit"] = limit
        records = self._models.execute_kw(
            self.db, self._uid, self.password,
            model, "search_read", [domain], kwargs,
        )
        return pd.DataFrame(records)
