from typing import List, Optional
from pydantic import BaseModel, Field


class UserProfileUpdate(BaseModel):
    nickname: Optional[str] = Field(default=None, max_length=40)
    avatar_url: Optional[str] = None
    avatar_base64: Optional[str] = None
    gender: Optional[str] = None  # 'male' | 'female' | 'unisex'
    height_cm: Optional[int] = Field(default=None, ge=120, le=220)
    body_type: Optional[str] = None  # 'slim' | 'standard' | 'athletic' | 'relaxed'
    is_registered: Optional[bool] = None


class GarmentUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    season: Optional[str] = None
    color_name: Optional[str] = None
    color_hex: Optional[str] = None
    brand: Optional[str] = None
    tags: Optional[str] = None
    notes: Optional[str] = None
    is_favorite: Optional[bool] = None


class OutfitItemPlacement(BaseModel):
    garment_id: int
    x: float = Field(default=50.0, description="画布水平位置百分比 0~100")
    y: float = Field(default=50.0, description="画布垂直位置百分比 0~100")
    scale: float = Field(default=1.0, description="缩放倍率 0.4~2.0")
    rotation: float = Field(default=0.0, description="旋转角度 -45~45")
    z_index: int = Field(default=1, description="层级顺序")


class AvatarPlacement(BaseModel):
    avatar_id: Optional[int] = None
    avatar_url: str
    x: float = 50.0
    y: float = 14.0
    scale: float = 0.62


class OutfitCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    occasion: str = "日常通勤"
    season: str = "四季"
    bg_style: str = "studio-warm"
    items: List[OutfitItemPlacement] = Field(default_factory=list)
    avatar: Optional[AvatarPlacement] = None
    cover_url: str = ""
    notes: str = ""


class OutfitUpdate(BaseModel):
    name: Optional[str] = None
    occasion: Optional[str] = None
    season: Optional[str] = None
    bg_style: Optional[str] = None
    items: Optional[List[OutfitItemPlacement]] = None
    avatar: Optional[AvatarPlacement] = None
    cover_url: Optional[str] = None
    notes: Optional[str] = None


class WearLogCreate(BaseModel):
    wear_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    outfit_id: int
    mood: str = "状态在线"
    weather: str = ""
    note: str = ""


class ParsedPartConfirm(BaseModel):
    temp_file: str
    name: str
    category: str
    season: str = "四季"
    color_name: str = "燕麦米"
    color_hex: str = "#E2D6C3"
    brand: str = ""
    tags: str = "全身照拆套"
    x: float = 50.0
    y: float = 50.0
    scale: float = 1.0
    z_index: int = 2


class FullbodyConfirmRequest(BaseModel):
    outfit_name: str = "我的全身穿搭拆解"
    occasion: str = "日常通勤"
    season: str = "四季"
    save_outfit: bool = True
    save_head_avatar: bool = True
    head_temp_file: Optional[str] = None
    head_name: str = "我的专属头像"
    original_url: str = ""
    parts: List[ParsedPartConfirm] = Field(default_factory=list)


class TryOnRequest(BaseModel):
    model_type: str = Field(default="male", description="'male' | 'female' | 'custom'")
    pose: str = Field(default="apose", description="预设无脸模特姿势 ID")
    person_base64: Optional[str] = None
    bg_scene: str = Field(default="studio", description="'studio'|'cafe'|'beach'|'bedroom'|'street_night'|'park'|'boutique'|'custom_bg'")
    bg_base64: Optional[str] = None
    garment_ids: List[int] = Field(default_factory=list)
    steps: int = Field(default=24, ge=16, le=36)


class AIProviderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    api_base: str = Field(..., min_length=8, max_length=240)
    api_key: str = Field(..., min_length=4, max_length=300)
    model: str = Field(default="gpt-image-1.5", min_length=1, max_length=120)
    set_active: bool = True


class AIProviderUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    api_base: Optional[str] = Field(default=None, min_length=8, max_length=240)
    api_key: Optional[str] = Field(default=None, max_length=300)
    model: Optional[str] = Field(default=None, min_length=1, max_length=120)
    set_active: Optional[bool] = None


class AIProviderProbeRequest(BaseModel):
    api_base: str = Field(..., min_length=8, max_length=240)
    api_key: Optional[str] = Field(default=None, max_length=300)
    provider_id: Optional[int] = None


class WebAdminLoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)
