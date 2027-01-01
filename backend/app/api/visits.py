"""The site tells the API that a person opened a page (frontend/app/visit/route.ts). Only the site's key may."""
from __future__ import annotations

import redis
from fastapi import APIRouter, Depends, Query, Request, Response

from ..demand import FORWARD_SCOPE, record_visit
from ..deps import Principal, get_redis, require

router = APIRouter(prefix="/api/v1", include_in_schema=False)


# No rate limit on the key: every visitor shares the site's. record_visit limits each visitor.
@router.post("/visits", status_code=204)
def visit(request: Request, lookup: bool = Query(False), client: redis.Redis = Depends(get_redis),
          principal: Principal = Depends(require(FORWARD_SCOPE))) -> Response:
    record_visit(client, request, principal, lookup=lookup)
    return Response(status_code=204)
