from sqlmodel import SQLModel, create_engine, Session, Field
from typing import Optional

DATABASE_URL = "sqlite:///fair_assessment.db"
engine = create_engine(DATABASE_URL, echo=False)

class ProfileDB(SQLModel, table=True):
    __tablename__ = "profiledb"
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    domain: str
    accepted_identifiers: str = "[]"
    custom_identifiers: str = "[]"
    required_metadata_fields: str = "[]"
    custom_metadata_fields: str = "[]"
    check_discoverability: bool = True
    accepted_formats: str = "[]"
    required_vocabulary: Optional[str] = None
    custom_vocabularies: str = "[]"
    require_related_resources: bool = False
    accepted_licenses: str = "[]"
    required_license: Optional[str] = None
    required_provenance_fields: str = '["creator", "provenance_date"]'
    community_standard: Optional[str] = None
    min_vocab_fairness_level: str = "none"
    # FAIR-Checker replication flags
    check_rdf_triples: bool = False
    min_url_authorities: int = 0
    require_dcat_properties: bool = False
    # F-UJI / I1 replication flag — where to detect file format
    #   "metadata"     : read from API response (default)
    #   "landing_page" : HTTP request to access URL (F-UJI style)
    #   "both"         : try metadata first, fall back to landing page
    i1_check_source: str = "metadata"
    # F-UJI / A1 replication flag — require explicit access level declaration
    check_access_level: bool = False
    # FAIR-Checker / A1 flag — accept open license as access-rights evidence
    a1_license_fallback: bool = False
    # F-UJI / I2 replication flag — detect vocabs by namespace URI not keyword
    i2_namespace_check: bool = False
    # I2 — vocabularies excluded from namespace scan (JSON array of strings)
    excluded_vocabularies: str = "[]"
    # R1.1 validation flags
    r1_1_spdx_check: bool = False
    r1_1_require_license_uri: bool = False
    # R1.2 — require PROV-O or PAV ontology URI
    r1_2_require_prov_ontology: bool = False
    # R1 — require measured variables / observation types in metadata
    r1_check_measured_variables: bool = False
    # R1 — FsF-R1-01M-1: resource type declared in metadata
    r1_check_resource_type: bool = False
    # R1 — FsF-R1-01M-2: file format / type info in metadata
    r1_check_file_type_info: bool = False
    # R1.3 — list of required community standards (JSON array of strings)
    required_community_standards: str = "[]"


class AssessmentHistoryDB(SQLModel, table=True):
    __tablename__ = "assessmenthistorydb"
    id: Optional[int] = Field(default=None, primary_key=True)
    doi: str
    profile_name: str
    overall_score: float
    f_score: float
    a_score: float
    i_score: float
    r_score: float
    maturity_level: str = ""
    maturity_description: str = ""
    results_json: str
    profile_snapshot: str = "{}"
    created_at: str

def remove_old_columns(db_engine) -> list:
    """Repairs a profile table that was made by an earlier version.

    A column that no longer exists in ProfileDB but may not be empty makes
    every new profile fail. The table is then copied to one with the current
    columns. All profiles and their ids are kept.
    """
    table = ProfileDB.__table__
    current = [column.name for column in table.columns]
    with db_engine.begin() as connection:
        rows = connection.exec_driver_sql(
            "PRAGMA table_info(profiledb)").fetchall()
        existing = [row[1] for row in rows]
        old = [name for name in existing if name not in current]
        missing = [name for name in current if name not in existing]
        if not old or missing:
            return []
        names = ", ".join(current)
        connection.exec_driver_sql(
            "ALTER TABLE profiledb RENAME TO profiledb_old")
        table.create(connection)
        connection.exec_driver_sql(
            f"INSERT INTO profiledb ({names}) "
            f"SELECT {names} FROM profiledb_old")
        connection.exec_driver_sql("DROP TABLE profiledb_old")
        return old


def create_db():
    SQLModel.metadata.create_all(engine)
    remove_old_columns(engine)

def get_session():
    with Session(engine) as session:
        yield session
