"""
Registro central de todos os scrapers modulares do Job Hunter AI.
- Portais BR ativos (100% HTTP/JSON/HTML puro).
- Módulo Internacional (EN) opcional, DESLIGADO por padrão (`incluir_vagas_ingles=False`).
- Portais bloqueados por anti-bot/Cloudflare isolados em espera (sem quebrar a coleta).
"""

from typing import List, Type
from scrapers.base import BaseScraper
from scrapers.vagaspj import VagasPJScraper
from scrapers.solides import SolidesScraper
from scrapers.gupy import GupyScraper
from scrapers.linkedin import LinkedInScraper
from scrapers.remotar import RemotarScraper
from scrapers.apinfo import APInfoScraper
from scrapers.programathor import ProgramaThorScraper
from scrapers.nerdin import NerdinScraper
from scrapers.geekhunter import GeekHunterScraper
from scrapers.trampos import TramposScraper
from scrapers.guiadeti import GuiaDeTIScraper
from scrapers.github_vagas import GitHubVagasScraper
from scrapers.consultorias_ti import ConsultoriasTIScraper
from scrapers.infojobs import InfoJobsScraper
from scrapers.catho import CathoScraper
from scrapers.bebee import BeBeeScraper
from scrapers.freelas99 import Freelas99Scraper
from scrapers.workana import WorkanaScraper
from scrapers.ats_publicos import ATSPublicosScraper
from scrapers.internacional import InternacionalScraper
from scrapers.vagascom import VagasComScraper
from scrapers.indeed import IndeedScraper
from scrapers.jooble import JoobleScraper

# Portais brasileiros ativos na coleta padrão (PT-BR)
SCRAPERS_ATIVOS: List[Type[BaseScraper]] = [
    # Originais otimizados (HTTP/JSON puro)
    VagasPJScraper,
    SolidesScraper,
    GupyScraper,
    LinkedInScraper,
    # Prioridade 1 — TI / PJ / Remoto BR
    RemotarScraper,
    APInfoScraper,
    GuiaDeTIScraper,
    GitHubVagasScraper,
    ConsultoriasTIScraper,
    NerdinScraper,
    ProgramaThorScraper,
    GeekHunterScraper,
    TramposScraper,
    # Prioridade 2 — Alto Volume BR (filtro rígido PJ/Não-CLT)
    InfoJobsScraper,
    CathoScraper,
    BeBeeScraper,
    # Prioridade 3 — Freelancer / Projetos BR
    Freelas99Scraper,
    WorkanaScraper,
    # Prioridade 4 — ATS Públicos (Greenhouse / Lever BR; sem Kenoby)
    ATSPublicosScraper,
]

# Módulo opcional desligado por padrão (incluir_vagas_ingles=False)
SCRAPERS_INTERNACIONAIS_OPCIONAIS: List[Type[BaseScraper]] = [
    InternacionalScraper,
]

# Portais em espera por bloqueio anti-bot/Cloudflare (HTTP 403)
SCRAPERS_BLOQUEADOS_ESPERA: List[Type[BaseScraper]] = [
    VagasComScraper,
    IndeedScraper,
    JoobleScraper,
]

TODOS_PORTAIS_NOMES: List[str] = [
    cls.portal_name for cls in SCRAPERS_ATIVOS
] + [
    cls.portal_name for cls in SCRAPERS_INTERNACIONAIS_OPCIONAIS
]
