import hashlib
import hmac
import ipaddress
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Limits:
    per_minute: int
    per_day: int
    total_per_day: int


@dataclass(frozen=True)
class Refusal:
    scope: str  # "minute", "day" or "total"
    limit: int
    retry_after: int


def user_id(ip: str, secret: str, now: datetime) -> str:
    """Changes every UTC day, so a user cannot be followed from one day to the next."""
    try:
        address = ipaddress.ip_address(ip)
        if address.version == 6:
            # One subscriber usually holds a whole /64.
            ip = str(ipaddress.ip_network(f"{ip}/64", strict=False))
    except ValueError:
        pass
    return hmac.new(secret.encode(), f"{now:%Y-%m-%d}|{ip}".encode(), hashlib.sha256).hexdigest()[:16]


def check(counter, limits: Limits, user: str, now: datetime, owner: bool) -> Refusal | None:
    """Count this compile, or say which limit it would exceed. Fixed UTC windows."""
    to_minute = 60 - now.second
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    to_midnight = max(1, int((midnight - now).total_seconds()))
    rules = [("total", f"all#{now:%Y-%m-%d}", limits.total_per_day, to_midnight)]
    if not owner:
        rules = [
            ("minute", f"{user}#{now:%Y-%m-%dT%H:%M}", limits.per_minute, to_minute),
            ("day", f"{user}#{now:%Y-%m-%d}", limits.per_day, to_midnight),
        ] + rules
    for scope, key, limit, retry_after in rules:
        expires = int(now.timestamp()) + retry_after + 3600
        if not counter.take(key, limit, expires):
            return Refusal(scope, limit, retry_after)
    return None


class MemoryCounter:
    """For local runs and tests; each process counts on its own."""

    def __init__(self):
        self._counts: dict[str, int] = {}
        self._lock = threading.Lock()

    def take(self, key: str, limit: int, expires: int) -> bool:
        with self._lock:
            if self._counts.get(key, 0) >= limit:
                return False
            self._counts[key] = self._counts.get(key, 0) + 1
            return True


class DynamoCounter:
    def __init__(self, table: str):
        import boto3
        from botocore.config import Config

        config = Config(connect_timeout=2, read_timeout=2, retries={"max_attempts": 2})
        self._client = boto3.client("dynamodb", config=config)
        self._table = table

    def take(self, key: str, limit: int, expires: int) -> bool:
        try:
            self._client.update_item(
                TableName=self._table,
                Key={"id": {"S": key}},
                UpdateExpression="ADD hits :one SET expires = :expires",
                ConditionExpression="attribute_not_exists(hits) OR hits < :limit",
                ExpressionAttributeValues={
                    ":one": {"N": "1"},
                    ":limit": {"N": str(limit)},
                    ":expires": {"N": str(expires)},
                },
            )
        except self._client.exceptions.ConditionalCheckFailedException:
            return False
        return True
