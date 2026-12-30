"""Búsqueda web limitada a sitios elegidos (CLAUDE.md §21, tarea 1; plan aprobado el 30 dic. 2026).

- Tres grupos de sitios, cada uno una consulta (``include_domains`` en Tavily, ``site:`` en Brave): gobierno
  de Colombia, organismos y fundaciones, y prensa y revistas. En cada grupo, primero lo que el cliente pidió
  como prioritario (``priority``). Los sitios salen de la tabla de la tarea 0 (§21).
- **Nunca se pide el texto completo de una página**, en ningún sitio: solo título, enlace, un fragmento
  corto y la fecha (``api.sources.tavily``). Varios de estos sitios prohíben copiar o el acceso automático
  (camino C de la tarea 0): el investigador abre el enlace en su navegador.
- Acceso: «Acceso no indicado por la fuente» (R2): el buscador no dice si una página es libre o de pago.
- Respaldo: si Tavily se queda sin cupo (432/433) y hay ``BRAVE_API_KEY``, la misma consulta va a Brave.
  Sin Brave, :data:`MONTH_EXHAUSTED`; las demás fuentes siguen igual.
- Los resultados se muestran y no se guardan (las condiciones de Tavily no dan ese derecho; las de Brave lo
  prohíben). Solo se cuentan los créditos (``api.sources.web_usage``).
"""

from __future__ import annotations

from dataclasses import dataclass

from api.sources import brave, tavily
from api.sources.http import Fetch, Post
from api.sources.model import Access, SourceError, SourcePage, SourceQuotaExhausted, SourceResult, host_of

MONTH_EXHAUSTED = "Se acabaron las búsquedas web de este mes; vuelven el 1.º"
NOT_CONFIGURED = "La búsqueda web no está configurada en este servidor (falta la clave de Tavily)."
MAX_RESULTS = tavily.MAX_RESULTS


@dataclass(frozen=True)
class Site:
    domain: str  # sin «www.»: Tavily filtra por dominio
    name: str  # «plataforma» que ve el investigador
    priority: bool = False  # en la lista prioritaria del cliente (30 dic. 2026)


@dataclass(frozen=True)
class Group:
    label: str
    sites: tuple[Site, ...]

    @property
    def domains(self) -> tuple[str, ...]:
        return tuple(s.domain for s in self.sites)


GROUPS: dict[str, Group] = {
    "web_gov": Group("Gobierno de Colombia", (
        Site("mineducacion.gov.co", "Ministerio de Educación Nacional (MEN)", True),
        Site("icfes.gov.co", "ICFES", True),
        Site("dnp.gov.co", "Departamento Nacional de Planeación (DNP)", True),
        Site("archivogeneral.gov.co", "Archivo General de la Nación (AGN)", True),
        Site("dane.gov.co", "DANE"),
        Site("suin-juriscol.gov.co", "SUIN-Juriscol"),
        Site("funcionpublica.gov.co", "Función Pública (Gestor Normativo)"),
        Site("camara.gov.co", "Cámara de Representantes"),
        Site("senado.gov.co", "Senado de la República"),
        Site("secretariasenado.gov.co", "Secretaría del Senado"),
        Site("imprenta.gov.co", "Imprenta Nacional (Gaceta del Congreso)"),
        Site("datos.gov.co", "Datos abiertos de Colombia"),
        Site("bibliotecanacional.gov.co", "Biblioteca Nacional de Colombia"),
    )),
    "web_org": Group("Organismos y fundaciones", (
        Site("iadb.org", "Banco Interamericano de Desarrollo (BID)", True),
        Site("fecode.edu.co", "FECODE (y su revista Educación y Cultura)", True),
        Site("ascun.org.co", "ASCUN", True),
        Site("oecd.org", "OCDE"),
        Site("lleceunesco.org", "LLECE"),
        Site("unesco.org", "UNESCO"),
        Site("unicef.org", "UNICEF"),
        Site("fundacionexe.org.co", "Fundación Empresarios por la Educación"),
        Site("fedesarrollo.org.co", "Fedesarrollo"),
        Site("mpcindigena.org", "Mesa Permanente de Concertación con los Pueblos Indígenas"),
        Site("redttu.edu.co", "REDTTU"),
    )),
    "web_press": Group("Prensa y revistas", (
        Site("elespectador.com", "El Espectador", True),
        Site("eltiempo.com", "El Tiempo", True),
        Site("semana.com", "Semana", True),
    )),
}  # fmt: skip
GROUP_KEYS = tuple(GROUPS)
_SITES = {s.domain: s for g in GROUPS.values() for s in g.sites}


def platform(url: str) -> str:
    """Nombre del sitio de la lista («El Tiempo»); con un subdominio propio, también su nombre de servidor."""
    host = host_of(url).lower()
    for domain, site in _SITES.items():
        if host == domain:
            return site.name
        if host.endswith(f".{domain}"):
            return f"{site.name} ({host})"
    return host


@dataclass
class WebClients:
    tavily_key: str | None
    brave_key: str | None
    post: Post
    fetch: Fetch
    meter: tavily.CreditMeter

    @property
    def configured(self) -> bool:
        return bool(self.tavily_key or self.brave_key)

    def search(self, group: str, query: str, *, limit: int, timeout: float) -> SourcePage:
        domains = GROUPS[group].domains
        if self.tavily_key:
            try:
                answer = tavily.search(query, domains, post=self.post, api_key=self.tavily_key, limit=limit,
                                       timeout=timeout, meter=self.meter)  # fmt: skip
                return _page(group, answer, "tavily")
            except SourceQuotaExhausted:
                if not self.brave_key:
                    raise SourceQuotaExhausted(MONTH_EXHAUSTED) from None
        if not self.brave_key:
            raise SourceError(NOT_CONFIGURED)
        try:
            answer = brave.search(query, domains, fetch=self.fetch, api_key=self.brave_key, limit=limit,
                                  timeout=timeout, meter=self.meter)  # fmt: skip
        except SourceQuotaExhausted:
            raise SourceQuotaExhausted(MONTH_EXHAUSTED) from None
        return _page(group, answer, "brave")


def _page(group: str, answer: tavily.WebAnswer, provider: str) -> SourcePage:
    results = tuple(
        SourceResult(
            source=group, source_id=hit.url, rank=rank, title=hit.title, authors=(), more_authors=0,
            year=int(hit.published[:4]) if hit.published else None, venue=platform(hit.url), doc_type=None,
            language=None, doi=None, access=Access.NOT_STATED, url=hit.url, free_url=None,
            snippet=hit.snippet, published=hit.published,
        )  # fmt: skip
        for rank, hit in enumerate(answer.hits, start=1)
    )
    return SourcePage(group, None, results, provider=provider)  # el buscador no da un total
