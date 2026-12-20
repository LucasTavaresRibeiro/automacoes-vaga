"""
Interface padronizada e base resiliente para todos os scrapers do Job Hunter AI.
100% compatível com execução local e Streamlit Cloud (HTTP/JSON/HTML puro).
"""

import logging
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import requests

from config.keywords import JANELA_DIAS_PADRAO, MAX_PAGINAS_PADRAO, TIMEOUT_HTTP_PADRAO

logger = logging.getLogger(__name__)


@dataclass
class ScraperResult:
    portal: str
    status: str = "OK"  # "OK" | "Parcial" | "Bloqueado" | "Erro"
    vagas: List[Dict[str, Any]] = field(default_factory=list)
    observacao: str = ""
    erro: str = ""


class BaseScraper(ABC):
    portal_name: str = "Base"
    metodo_coleta: str = "HTTP"

    def __init__(self, timeout: int = TIMEOUT_HTTP_PADRAO) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,*/*;q=0.8",
        })

    def pausa_educada(self, minimo: float = 0.25, maximo: float = 0.75) -> None:
        time.sleep(random.uniform(minimo, maximo))

    def request_safe(
        self,
        url: str,
        method: str = "GET",
        retries: int = 2,
        headers: Optional[Dict[str, str]] = None,
        **kwargs,
    ) -> Optional[requests.Response]:
        """Executa requisição HTTP com timeout, retry e backoff em 429/5xx."""
        timeout = kwargs.pop("timeout", self.timeout)
        req_headers = dict(self.session.headers)
        if headers:
            req_headers.update(headers)

        last_resp = None
        for tentativa in range(retries + 1):
            try:
                resp = self.session.request(
                    method, url, headers=req_headers, timeout=timeout, **kwargs
                )
                last_resp = resp
                if resp.status_code == 200:
                    return resp
                if resp.status_code in (429, 500, 502, 503, 504) and tentativa < retries:
                    wait = (1.8 ** (tentativa + 1)) + random.uniform(0.3, 1.0)
                    time.sleep(wait)
                    continue
                return resp
            except requests.RequestException as e:
                if tentativa < retries:
                    time.sleep(1.2 + random.uniform(0.2, 0.8))
                    continue
                logger.warning("[%s] Falha HTTP em %s: %s", self.portal_name, url, e)
                return last_resp
        return last_resp

    @staticmethod
    def dentro_da_janela(data_str: Optional[str], janela_dias: int = JANELA_DIAS_PADRAO) -> bool:
        """Verifica se uma data ISO/BR está dentro da janela configurada (se inválida/ausente, retorna True)."""
        if not data_str:
            return True
        raw = str(data_str).strip()
        agora = datetime.now(timezone.utc)
        limite = agora - timedelta(days=janela_dias)
        formatos = [
            "%Y-%m-%dT%H:%M:%S.%fZ",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d/%m/%y",
        ]
        # Remove offset timezone simples para parse uniforme
        limpo = raw.split("+")[0]
        if limpo.count("-") >= 3 and "T" in limpo:
            # Ex: 2026-12-08T15:53:03.265-03:00
            partes = limpo.split("T")
            hora = partes[1].split("-")[0]
            limpo = f"{partes[0]}T{hora}"

        for fmt in formatos:
            try:
                dt = datetime.strptime(limpo[:26], fmt).replace(tzinfo=timezone.utc)
                return dt >= limite
            except ValueError:
                continue
        return True

    def formatar_vaga(
        self,
        id_vaga: str,
        titulo: str,
        empresa: str,
        localizacao: str = "Remoto",
        descricao: str = "",
        badge_contrato: str = "",
        badge_modalidade: str = "",
        data_publicacao: str = "",
    ) -> Dict[str, Any]:
        return {
            "ID_Vaga": str(id_vaga).strip(),
            "Titulo": str(titulo or "").strip(),
            "Empresa": str(empresa or self.portal_name).strip(),
            "Localizacao": str(localizacao or "Brasil").strip(),
            "Descricao": str(descricao or "").strip(),
            "Portal": self.portal_name,
            "Badge_Contrato": str(badge_contrato or "").strip(),
            "Badge_Modalidade": str(badge_modalidade or "").strip(),
            "Data_Publicacao": str(data_publicacao or "").strip(),
        }

    @abstractmethod
    def coletar(
        self,
        queries: List[str],
        max_paginas: int = MAX_PAGINAS_PADRAO,
        janela_dias: int = JANELA_DIAS_PADRAO,
    ) -> ScraperResult:
        """Executa a coleta isolada para este portal e retorna ScraperResult."""
        pass

    def fechar(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass
