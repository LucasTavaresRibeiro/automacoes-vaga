"""
Matriz centralizada de palavras-chave, categorias técnicas e parâmetros de coleta
do Job Hunter AI — alinhada às Versões A (RPA/UiPath) e B (Sustentação N2/N3 SRE)
do currículo de Lucas Ribeiro.
"""

from typing import Dict, List

# Configurações padrão de profundidade, janela temporal e vagas em inglês
JANELA_DIAS_PADRAO: int = 30
MAX_PAGINAS_PADRAO: int = 5
TIMEOUT_HTTP_PADRAO: int = 18
INCLUIR_VAGAS_INGLES_PADRAO: bool = False  # Remotos internacionais/EN desligados por padrão

# Matriz completa de palavras-chave por grupo/categoria (alinhada aos CVs A e B)
KEYWORDS_POR_CATEGORIA: Dict[str, List[str]] = {
    "RPA / UiPath": [
        "RPA",
        "UiPath",
        "Desenvolvedor RPA",
        "Desenvolvedor UiPath",
        "Analista RPA",
        "Sustentação RPA",
        "Automação de Processos",
        "Power Automate",
        "Automação Python",
        "CoE RPA",
        "Hiperautomação",
        "REFramework",
        "Orchestrator",
    ],
    "Sustentação": [
        "Analista de Sustentação",
        "Analista de Sustentação Sênior",
        "Sustentação N2",
        "Sustentação N3",
        "Sustentação de Sistemas",
        "Sustentação de Aplicações",
        "Suporte a Aplicações",
        "SRE",
    ],
    "Suporte / HelpDesk": [
        "Service Desk N1",
        "Service Desk N2",
        "Service Desk",
        "Help Desk",
        "Suporte N1",
        "Suporte N2",
        "Suporte N3",
        "Analista de Suporte N2",
        "Analista de Suporte N3",
        "Líder de Suporte",
        "Analista de Suporte",
    ],
    "Infraestrutura / Redes": [
        "Operações de TI",
        "NOC",
        "Monitoramento Zabbix Grafana",
        "Windows Server",
    ],
}

# Lista plana com todas as palavras-chave configuradas
TODAS_KEYWORDS: List[str] = [
    kw for grupo in KEYWORDS_POR_CATEGORIA.values() for kw in grupo
]

# Queries estratégicas de alto retorno para portais baseados em busca por termo
# Foco principal: Trilha A (RPA/UiPath/Python) + Trilha B (Sustentação N2/N3/SRE)
QUERIES_PRINCIPAIS: List[str] = [
    # Trilha A — RPA & Automação (CV Versão A)
    "RPA",
    "UiPath",
    "Desenvolvedor RPA",
    "Sustentação RPA",
    "Automação de Processos",
    "Power Automate",
    "Automação Python",
    # Trilha B — Sustentação N2/N3 & SRE (CV Versão B)
    "Analista de Sustentação",
    "Sustentação de Sistemas",
    "Sustentação N2",
    "Sustentação N3",
    "Suporte a Aplicações",
    "SRE",
    # Trilha complementar — Service Desk / Suporte N1/N2/N3 & Operações
    "Service Desk",
    "Analista de Suporte",
    "Suporte N2",
    "Operações de TI",
]

# Queries enxutas para plataformas freelancer (99Freelas / Workana)
# Alinhadas ao que gera maior conversão e margem no perfil (RPA, Python, Low-Code, SQL)
QUERIES_FREELANCER: List[str] = [
    "RPA",
    "UiPath",
    "Automação Python",
    "Web Scraping",
    "Power Automate",
    "Power Apps",
    "SQL Oracle",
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
