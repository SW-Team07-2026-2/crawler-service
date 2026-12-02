"""Catalog 공개 API 읽기 - 관리자가 승인한 팀(Catalog 에 있음)의 지금 값과 앨범, 피지컬, 굿즈 목록.
크롤러는 이 값으로 추가분(새 굿즈, 새 피지컬)만 담은 항목을 만듭니다 (pipeline._additions)."""
import json
from datetime import timedelta
from urllib.parse import quote

TTL = timedelta(hours=1)   # 한 실행 안에서는 같은 팀을 다시 부르지 않음


class Catalog:
    def __init__(self, http, base_url: str):
        self.http = http
        self.base_url = base_url.rstrip("/")

    def artist(self, artist_id: int) -> dict:
        """GET /api/catalog/artists/{artistId} - 이름, 장르, 레이블, 데뷔 연도와 albums, physicalAlbums, goods

        :param artist_id: Catalog 아티스트 id (크롤러 artist_link site=catalog)
        """
        body = self.http.get("catalog", f"{self.base_url}/api/catalog/artists/{artist_id}", max_age=TTL)
        return json.loads(body)["result"]

    def search_artists(self, name: str) -> list[dict]:
        """GET /api/catalog/search/artists?q= - 이름 검색 첫 쪽 (id, name)

        :param name: 크롤러 아티스트 이름 (Catalog 연결이 없을 때 찾기용)
        """
        body = self.http.get("catalog", f"{self.base_url}/api/catalog/search/artists?q={quote(name[:100])}&size=20", max_age=TTL)
        return json.loads(body)["result"]["items"]
