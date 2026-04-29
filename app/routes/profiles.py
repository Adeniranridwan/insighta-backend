import csv
import io
import uuid
import httpx
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import asc, desc

from app.database import get_db
from app.models import Profile, User
from app.schemas import (
    ProfileListResponse, ProfileOut,
    ProfileCreateRequest, ProfileCreateResponse,
)
from app.auth.dependencies import get_current_user, require_admin

router = APIRouter()

SORT_FIELDS = {
    "age":                Profile.age,
    "created_at":         Profile.created_at,
    "gender_probability":  Profile.gender_probability,
    "country_probability": Profile.country_probability,
}


def _pagination_links(request: Request, page: int, limit: int, total: int) -> dict:
    base = str(request.url).split("?")[0]
    params = dict(request.query_params)
    total_pages = max(1, -(-total // limit))

    def make_url(p: int) -> str:
        params["page"]  = str(p)
        params["limit"] = str(limit)
        qs = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{base}?{qs}"

    return {
        "self": make_url(page),
        "next": make_url(page + 1) if page < total_pages else None,
        "prev": make_url(page - 1) if page > 1 else None,
    }


def _build_query(db, gender, age_group, country_id, min_age, max_age,
                  min_gender_probability, min_country_probability):
    q = db.query(Profile)
    if gender:
        q = q.filter(Profile.gender == gender)
    if age_group:
        q = q.filter(Profile.age_group == age_group)
    if country_id:
        q = q.filter(Profile.country_id == country_id.upper())
    if min_age is not None:
        q = q.filter(Profile.age >= min_age)
    if max_age is not None:
        q = q.filter(Profile.age <= max_age)
    if min_gender_probability is not None:
        q = q.filter(Profile.gender_probability >= min_gender_probability)
    if min_country_probability is not None:
        q = q.filter(Profile.country_probability >= min_country_probability)
    return q


# ── GET /api/profiles ─────────────────────────────────────────────────────────

@router.get("/profiles", response_model=ProfileListResponse)
def get_profiles(
    request: Request,
    gender: str | None = None,
    age_group: str | None = None,
    country_id: str | None = None,
    min_age: int | None = None,
    max_age: int | None = None,
    min_gender_probability: float | None = None,
    min_country_probability: float | None = None,
    sort_by: str = "created_at",
    order: str = "asc",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if sort_by not in SORT_FIELDS:
        raise HTTPException(status_code=422, detail="Invalid sort_by field")
    if order not in ("asc", "desc"):
        raise HTTPException(status_code=422, detail="order must be 'asc' or 'desc'")

    query = _build_query(db, gender, age_group, country_id, min_age, max_age,
                         min_gender_probability, min_country_probability)

    sort_col = SORT_FIELDS[sort_by]
    query    = query.order_by(asc(sort_col) if order == "asc" else desc(sort_col))

    total   = query.count()
    offset  = (page - 1) * limit
    results = query.offset(offset).limit(limit).all()

    return {
        "status":      "success",
        "page":        page,
        "limit":       limit,
        "total":       total,
        "total_pages": max(1, -(-total // limit)),
        "links":       _pagination_links(request, page, limit, total),
        "data":        results,
    }


# ── GET /api/profiles/search ──────────────────────────────────────────────────

@router.get("/profiles/search", response_model=ProfileListResponse)
def search_profiles(
    request: Request,
    q: str = Query(..., min_length=1),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.nlp_parser import parse_nl_query
    filters = parse_nl_query(q)
    if filters is None:
        raise HTTPException(status_code=400, detail="Unable to interpret query")

    query = _build_query(
        db,
        gender=filters.get("gender"),
        age_group=filters.get("age_group"),
        country_id=filters.get("country_id"),
        min_age=filters.get("min_age"),
        max_age=filters.get("max_age"),
        min_gender_probability=None,
        min_country_probability=None,
    )

    total   = query.count()
    offset  = (page - 1) * limit
    results = query.offset(offset).limit(limit).all()

    return {
        "status":      "success",
        "page":        page,
        "limit":       limit,
        "total":       total,
        "total_pages": max(1, -(-total // limit)),
        "links":       _pagination_links(request, page, limit, total),
        "data":        results,
    }


# ── GET /api/profiles/export  ← MUST be before /{profile_id} ─────────────────

@router.get("/profiles/export")
def export_profiles(
    request: Request,
    format: str = Query(default="csv"),
    gender: str | None = None,
    age_group: str | None = None,
    country_id: str | None = None,
    min_age: int | None = None,
    max_age: int | None = None,
    sort_by: str = "created_at",
    order: str = "asc",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if format != "csv":
        raise HTTPException(status_code=400, detail="Only format=csv is supported")
    if sort_by not in SORT_FIELDS:
        raise HTTPException(status_code=422, detail="Invalid sort_by field")

    query = _build_query(db, gender, age_group, country_id, min_age, max_age, None, None)
    sort_col = SORT_FIELDS[sort_by]
    query    = query.order_by(asc(sort_col) if order == "asc" else desc(sort_col))
    profiles = query.all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "id", "name", "gender", "gender_probability",
        "age", "age_group", "country_id", "country_name",
        "country_probability", "created_at",
    ])
    for p in profiles:
        writer.writerow([
            str(p.id), p.name, p.gender, p.gender_probability,
            p.age, p.age_group, p.country_id, p.country_name,
            p.country_probability, p.created_at.isoformat(),
        ])

    output.seek(0)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="profiles_{timestamp}.csv"'},
    )


# ── GET /api/profiles/{id} ────────────────────────────────────────────────────

@router.get("/profiles/{profile_id}", response_model=ProfileCreateResponse)
def get_profile(
    profile_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = db.query(Profile).filter(Profile.id == profile_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"status": "success", "data": profile}


# ── POST /api/profiles  (admin only) ─────────────────────────────────────────

@router.post("/profiles", response_model=ProfileCreateResponse, status_code=201)
async def create_profile(
    body: ProfileCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    name = body.name.strip()

    existing = db.query(Profile).filter(Profile.name == name).first()
    if existing:
        raise HTTPException(status_code=409, detail="Profile already exists")

    async with httpx.AsyncClient(timeout=10) as client:
        gender_resp  = await client.get(f"https://api.genderize.io/?name={name}")
        age_resp     = await client.get(f"https://api.agify.io/?name={name}")
        country_resp = await client.get(f"https://api.nationalize.io/?name={name}")

    gender_data  = gender_resp.json()
    age_data     = age_resp.json()
    country_data = country_resp.json()

    gender      = gender_data.get("gender") or "unknown"
    gender_prob = gender_data.get("probability") or 0.0
    age_val     = age_data.get("age") or 0

    countries      = country_data.get("country", [])
    top_country    = countries[0] if countries else {}
    country_id_val = top_country.get("country_id", "XX")
    country_prob   = top_country.get("probability", 0.0)

    country_names = {
        "NG": "Nigeria", "GH": "Ghana", "KE": "Kenya", "ZA": "South Africa",
        "EG": "Egypt", "US": "United States", "GB": "United Kingdom",
        "FR": "France", "DE": "Germany", "IN": "India", "BR": "Brazil",
        "CA": "Canada", "AU": "Australia", "CN": "China", "JP": "Japan",
        "TZ": "Tanzania", "ET": "Ethiopia", "CM": "Cameroon", "SN": "Senegal",
        "MA": "Morocco", "MX": "Mexico", "UG": "Uganda", "AO": "Angola",
    }
    country_name = country_names.get(country_id_val, country_id_val)

    if age_val < 13:
        age_group = "child"
    elif age_val < 20:
        age_group = "teenager"
    elif age_val < 60:
        age_group = "adult"
    else:
        age_group = "senior"

    profile = Profile(
        id=uuid.uuid4(),
        name=name,
        gender=gender,
        gender_probability=gender_prob,
        age=age_val,
        age_group=age_group,
        country_id=country_id_val,
        country_name=country_name,
        country_probability=country_prob,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    return {"status": "success", "data": profile}


# ── DELETE /api/profiles/{id}  (admin only) ───────────────────────────────────

@router.delete("/profiles/{profile_id}")
def delete_profile(
    profile_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    profile = db.query(Profile).filter(Profile.id == profile_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    db.delete(profile)
    db.commit()
    return {"status": "success", "message": "Profile deleted"} 