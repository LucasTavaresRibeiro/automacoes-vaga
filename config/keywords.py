"""
Matriz centralizada de palavras-chave, categorias técnicas e parâmetros de coleta
do Job Hunter AI.
"""

from typing import Dict, List

# Configurações padrão de profundidade, janela temporal e vagas em inglês
JANELA_DIAS_PADRAO: int = 30
MAX_PAGINAS_PADRAO: int = 5
TIMEOUT_HTTP_PADRAO: int = 18
INCLUIR_VAGAS_INGLES_PADRAO: bool = False  # Remotos internacionais/EN desligados por padrão

# Matriz completa de palavras-chave por grupo/categoria
KEYWORDS_POR_CATEGORIA: Dict[str, List[str]] = {
    "RPA / UiPath": [
        "RPA",
        "UiPath",
        "Desenvolvedor RPA",
        "Analista RPA",
        "Sustentação RPA",
        "Automação de Processos",
        "CoE RPA",
        "Hiperautomação",
        "REFramework",
        "Orchestrator",
    ],
    "Sustentação": [
        "Analista de Sustentação",
        "Sustentação N2",
        "Sustentação N3",
        "Sustentação de Sistemas",
        "Suporte a Aplicações",
    ],
    "Suporte / HelpDesk": [
        "Suporte Técnico",
        "Suporte TI",
        "Analista de Suporte",
        "Suporte N1",
        "Suporte N2",
        "Suporte N3",
        "Help Desk",
        "HelpDesk",
        "Service Desk",
        "Field Service",
        "Atendimento Técnico",
    ],
    "Infraestrutura / Redes": [
        "Analista de Infraestrutura",
        "Infraestrutura de TI",
        "SysAdmin",
        "Administrador de Sistemas",
        "Administrador de Redes",
        "NOC",
        "Operações de TI",
        "Suporte Cloud",
        "Windows Server",
        "Analista de TI",
    ],
}

# Lista plana com todas as palavras-chave configuradas (31 termos)
TODAS_KEYWORDS: List[str] = [
    kw for grupo in KEYWORDS_POR_CATEGORIA.values() for kw in grupo
]

# Queries estratégicas de alto retorno para portais baseados em busca por termo
# (evita redundância excessiva mantendo cobertura total dos 4 grupos)
QUERIES_PRINCIPAIS: List[str] = [
    # RPA & Automação
    "RPA",
    "UiPath",
    "Desenvolvedor RPA",
    "Automação de Processos",
    # Sustentação
    "Analista de Sustentação",
    "Sustentação de Sistemas",
    "Suporte a Aplicações",
    # Suporte & HelpDesk
    "Analista de Suporte",
    "Suporte Técnico",
    "Suporte TI",
    "Help Desk",
    "Service Desk",
    # Infraestrutura & Operações
    "Analista de Infraestrutura",
    "Infraestrutura de TI",
    "SysAdmin",
    "NOC",
    "Suporte Cloud",
    "Analista de TI",
]

# Queries enxutas para plataformas freelancer (99Freelas / Workana)
QUERIES_FREELANCER: List[str] = [
    "RPA",
    "UiPath",
    "Automação",
    "Python automação",
    "Suporte TI",
    "Infraestrutura",
    "Windows Server",
]

# Portais de nicho Tech / PJ / Freela onde vagas sem menção explícita a CLT
# podem entrar marcadas como "Indefinido" (para validação do usuário)
PORTAIS_NICHO_PJ_TECH = {
    "VagasPJ",
    "APInfo",
    "ProgramaThor",
    "Nerdin",
    "GeekHunter",
    "Remotar",
    "Trampos.co",
    "Guia de TI",
    "GitHub Vagas",
    "Consultorias TI",
    "99Freelas",
    "Workana",
    "ATS Públicos",
    "LinkedIn",
    "Sólides",
    "Gupy",
    "Internacional (EN)",
}

# Portais 100% freelancer/projetos
PORTAIS_FREELANCER = {
    "99Freelas",
    "Workana",
}
