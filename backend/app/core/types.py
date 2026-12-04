from sqlalchemy import JSON, String
from sqlalchemy.dialects import postgresql

JSONBType = JSON().with_variant(postgresql.JSONB(), "postgresql")
INETType = String(45).with_variant(postgresql.INET(), "postgresql")
StringArrayType = JSON().with_variant(postgresql.ARRAY(String()), "postgresql")
