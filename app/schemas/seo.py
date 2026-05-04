from typing import Optional
from pydantic import BaseModel, ConfigDict

class SEOMetadataUpdate(BaseModel):
    title_tag: Optional[str] = None
    meta_description: Optional[str] = None
    canonical_url: Optional[str] = None
    og_title: Optional[str] = None
    og_description: Optional[str] = None
    og_image: Optional[str] = None

class SEOMetadataResponse(BaseModel):
    id: int
    product_id: int
    title_tag: Optional[str] = None
    meta_description: Optional[str] = None
    canonical_url: Optional[str] = None
    og_title: Optional[str] = None
    og_description: Optional[str] = None
    og_image: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
