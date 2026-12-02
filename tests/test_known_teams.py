"""Catalog 에 있는 팀 (artist_link, album_link site=catalog 또는 Studio 승인) - 전체를 다시 보내지 않고 추가분만"""
import json

from sqlalchemy import select, update

from crawler import db as dbm
from crawler import runner
from crawler.keys import norm

from conftest import FakeLlm, FakeStudio
from test_pipeline import ALBUMS, ARTISTS, INDIE, MAINSTREAM, items, pipeline, web

KEY = "a-pc4"
CATALOG = {"id": 4, "name": "검정치마", "genres": ["INDIE_ROCK", "PUNK"], "label": "비스포크", "debutYear": 2008,
           "albums": [{"id": 10, "artistId": 4, "title": "201", "type": "ALBUM", "genres": ["INDIE_ROCK"], "releasedAt": "2008-06-01"}],
           "physicalAlbums": [{"id": 7, "albumId": 10, "format": "LP", "name": "LP · 12inch"}],
           "goods": [{"id": 3, "artistId": 4, "name": "TEAM BABY 티셔츠", "category": "APPAREL"}]}


def known_team(sessions, w, album_link=True, catalog=CATALOG):
    """PC 팀 검정치마 - 키 맞춤 (MusicBrainz, 이름 -> a-pc4, Catalog id 4), 앨범 201 은 Catalog 10"""
    with sessions() as s:
        s.add(dbm.ArtistKey(key=KEY, name="검정치마"))
        s.add_all([dbm.ArtistLink(site="musicbrainz", site_id="bs", key=KEY),
                   dbm.ArtistLink(site="name", site_id=norm("검정치마"), key=KEY),
                   dbm.ArtistLink(site="catalog", site_id="4", key=KEY)])
        if album_link:
            s.add_all([dbm.AlbumLink(site="musicbrainz", site_id="rgA", key="b-rgA"), dbm.AlbumLink(site="catalog", site_id="10", key="b-rgA")])
        s.commit()
    w.add("api.indig.co.kr/api/catalog/artists/4", {"result": catalog})


def reviewed(artist="APPROVED", album="APPROVED"):
    return {"concerts": [], "artists": [{"source": "crawler", "external_id": KEY, "status": artist}] if artist else [],
            "albums": [{"source": "crawler", "external_id": "b-rgA", "status": album}] if album else []}


def sent_keys(studio, path):
    return [i["external_id"] for p, body in studio.posts if p == path for i in body["items"]]


def test_known_team_with_nothing_new_is_not_sent(sessions):
    w = web()
    known_team(sessions, w)
    studio = FakeStudio(reviewed=reviewed())
    runner.run("dawn", sessions, pipeline(sessions, w, studio), ["검정치마"])

    assert KEY not in sent_keys(studio, ARTISTS) and "b-rgA" not in sent_keys(studio, ALBUMS)
    assert sent_keys(studio, ARTISTS)                      # 실리카겔 (Catalog 에 없는 새 팀) 은 그대로 감
    assert items(sessions, "ARTIST")[KEY].status == "SENT" and items(sessions, "ARTIST")[KEY].studio_result == "APPROVED"
    assert items(sessions, "ALBUM")["b-rgA"].status == "SENT"


def test_only_new_goods_and_physicals_go_with_catalog_values(sessions):
    w = web()
    known_team(sessions, w)
    runner.run("dawn", sessions, pipeline(sessions, w, FakeStudio(reviewed=reviewed())), ["검정치마"])
    goods = [{"external_id": "web-1", "name": "TEAM BABY 티셔츠", "category": "APPAREL"},
             {"external_id": "web-2", "name": "새 에코백", "category": "BAG"}]
    physicals = [{"external_id": "d-1", "format": "LP", "name": "LP · 12inch"}, {"external_id": "d-2", "format": "CD", "name": "CD"}]
    with sessions() as s:
        for type_, key, field, value in (("ARTIST", KEY, "goods", goods), ("ALBUM", "b-rgA", "physical_albums", physicals)):
            row = s.scalar(select(dbm.Item).where(dbm.Item.type == type_, dbm.Item.key == key))
            payload = json.loads(row.payload_json) | {field: value, "evidence": [{"for": f"{field[:5] if type_ == 'ARTIST' else 'physical'}:{v['external_id']}", "url": "u"} for v in value]}
            row.payload_json, row.status, row.source_hash = json.dumps(payload, ensure_ascii=False), "READY", "changed-" + key
        s.commit()

    studio = FakeStudio(reviewed=reviewed())
    p = pipeline(sessions, w, studio)
    p.load_reviewed()
    p.send()

    artist = next(i for path, body in studio.posts if path == ARTISTS for i in body["items"])
    assert artist["external_id"] == KEY and artist["name"] == "검정치마"
    assert artist["genres"] == ["INDIE_ROCK", "PUNK"] and artist["label"] == "비스포크" and artist["debut_year"] == 2008   # Catalog 지금 값
    assert [g["name"] for g in artist["goods"]] == ["새 에코백"]                                   # 이미 있는 굿즈는 뺌
    assert artist["profile_url"] is None and artist["gender"] is None and "description" not in artist
    assert [e["for"] for e in artist["evidence"]][:1] == ["goods:web-2"]

    album = next(i for path, body in studio.posts if path == ALBUMS for i in body["items"])
    assert album["external_id"] == "b-rgA" and album["title"] == "201" and album["released_at"] == "2008-06-01"
    assert album["tracks"] is None and album["thumbnail_url"] is None
    assert [x["external_id"] for x in album["physical_albums"]] == ["d-2"]
    assert items(sessions, "ARTIST")[KEY].status == "SENT"


def test_same_title_under_other_key_is_held_and_new_album_goes(sessions):
    w = web()
    w.add("release-group?artist=bs", {"release-groups": [
        {"id": "rgA", "title": "201", "primary-type": "Album", "first-release-date": "2011-05-10"},
        {"id": "rgN", "title": "새 앨범", "primary-type": "Album", "first-release-date": "2026-11-20"}]})
    w.add("release?release-group=rgN", {"releases": [{"date": "2026-11-20", "media": [{"tracks": [{"title": "하나"}]}]}]})
    known_team(sessions, w, album_link=False)              # 201 은 Catalog 에 다른 키(시연)로 있음
    studio = FakeStudio(reviewed=reviewed(artist="REJECTED", album=None))   # 추가분을 거절한 팀도 계속 찾음
    runner.run("dawn", sessions, pipeline(sessions, w, studio), ["검정치마"])

    assert sent_keys(studio, ALBUMS).count("b-rgN") == 1 and "b-rgA" not in sent_keys(studio, ALBUMS)
    assert KEY not in sent_keys(studio, ARTISTS)          # Catalog 에 있는 팀은 전체를 보내지 않음 (승인 후보가 아니면 추가분도)
    assert items(sessions, "ALBUM")["b-rgA"].studio_result == "IN_CATALOG"


def test_known_team_is_not_skipped_by_judgement_and_links_by_name_when_approved(sessions):
    w = web()
    w.add("search/artists?q=", {"result": {"items": [{"id": 4, "name": "검정치마"}]}})
    w.add("api.indig.co.kr/api/catalog/artists/4", {"result": CATALOG})
    llm = FakeLlm(concerts={"PF100": INDIE, "PF200": MAINSTREAM}, genres={"검정치마": ["INDIE_ROCK"]}, mainstream={"검정치마"})
    runner.run("dawn", sessions, pipeline(sessions, w, FakeStudio(), llm), ["검정치마"])
    key = next(k for k, i in items(sessions, "ARTIST").items() if json.loads(i.payload_json)["name"] == "검정치마")
    assert items(sessions, "ARTIST")[key].status == "SKIPPED"   # 판단으로 뺀 팀

    # 관리자가 Studio 에서 승인 (Catalog 4) -> 이름으로 연결, 판단으로 빼지 않음
    with sessions() as s:
        s.execute(update(dbm.RawPage).values(fetched_at=dbm.now().replace(year=2000)))
        s.commit()
    studio = FakeStudio(reviewed={"concerts": [], "albums": [], "artists": [{"source": "crawler", "external_id": key, "status": "APPROVED"}]})
    llm.genres["검정치마"] = ["INDIE_ROCK", "PUNK"]
    runner.run("dawn", sessions, pipeline(sessions, w, studio, llm), ["검정치마"])
    assert items(sessions, "ARTIST")[key].status != "SKIPPED"
    assert key not in sent_keys(studio, ARTISTS)
    with sessions() as s:
        assert s.scalar(select(dbm.ArtistLink.site_id).where(dbm.ArtistLink.site == "catalog", dbm.ArtistLink.key == key)) == "4"
