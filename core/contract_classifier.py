"""
Classificador rigoroso de contratação (PJ / Cooperado / Freelancer / Temporário / CLT ou PJ / Indefinido),
detector de modalidade, filtro anti-ruído de área técnica e calculadora de score de aderência.
"""

import re
from dataclasses import dataclass
from typing import Optional
from config.keywords import PORTAIS_FREELANCER, PORTAIS_NICHO_PJ_TECH
from core.deduplicator import remover_acentos


@dataclass
class ClassificacaoVaga:
    aprovada: bool
    motivo_rejeicao: str  # "", "CLT_PURO", "RUIDO_AREA", "MODALIDADE", "EXTERIOR", "ENCERRADA"
    tipo_contrato: str    # "PJ", "Cooperado", "Freelancer / Autônomo", "Temporário", "CLT ou PJ", "Indefinido", "CLT Puro"
    modalidade: str       # "Remoto", "Híbrido", "Presencial", "Não informado"
    categoria: str        # "RPA / UiPath", "Sustentação", "Suporte / HelpDesk", "Infraestrutura / Redes", "Sistemas / TI"
    score_aderencia: int  # 0..100


# ==========================================
# REGEXES COMPILADOS (COM LIMITES DE PALAVRA)
# ==========================================

# 1. Relevância técnica (alinhada aos CVs A = RPA/UiPath e B = Sustentação N2/N3 SRE)
RE_TERMOS_AREA = re.compile(
    r"\b("
    r"rpa|uipath|ui\s*path|reframework|orchestrator|hiperautoma[cç][aã]o|"
    r"automa[cç][aã]o\s+de\s+processos|coe\s+rpa|power\s+automate|power\s+apps|powerapps|"
    r"python\s+automa[cç][aã]o|automa[cç][aã]o\s+python|rob[oô]\s+rpa|rpa\s+bot|"
    r"sustenta[cç][aã]o|ams|sre|site\s+reliability|"
    r"suporte\s+a\s+aplica[cç][oõ]es|suporte\s+n[123]|sustenta[cç][aã]o\s+n[123]|"
    r"suporte\s+t[eé]cnico|suporte\s+(?:de\s+)?ti|t[eé]cnico\s+de\s+suporte|"
    r"analista\s+de\s+suporte|especialista\s+(?:em|de)\s+suporte|l[ií]der\s+de\s+suporte|"
    r"service\s*desk|help\s*desk|helpdesk|"
    r"opera[cç][oõ]es\s+de\s+ti|noc|windows\s+server|monitoramento\s+[^\n]{0,30}(?:zabbix|grafana)|"
    r"low[\s-]*code|n8n|scraping"
    r")\b",
    re.IGNORECASE,
)

# 2. Blacklist de falsos positivos / fora de área / stacks fora dos CVs A e B no TÍTULO
RE_TITULO_RUIDO = re.compile(
    r"\b("
    r"est[aá]gio|estagi[aá]ri[oa]|jovem\s+aprendiz|aprendiz|"
    r"vendedor(?:a)?|vendas|comercial|executivo\s+de\s+vendas|inside\s+sales|sdr|bdr|"
    r"suporte\s+comercial|suporte\s+a\s+vendas|suporte\s+administrativo|suporte\s+de\s+vendas|"
    r"suporte\s+ao\s+cliente|suporte\s+a\s+clientes?|"
    r"telemarketing|call\s*center|operador\s+de\s+telemarketing|atendente\s+de\s+loja|caixa|"
    r"motorista|entregador|recepcionista|porteiro|zelador|limpeza|cozinheir[oa]|gar[cç]om|"
    r"rh|recursos\s+humanos|business\s+partner|departamento\s+pessoal|folha\s+de\s+pagamento|recrutador|"
    r"jur[ií]dic[oa]|advogad[oa]|contratos|licita[cç][oõ]es|"
    r"controladoria|cont[aá]bil|contador(?:a)?|fiscal|tribut[aá]ri[oa]|finan[cç]as|financeir[oa]|faturamento|"
    r"compras|comprador(?:a)?|marketing|growth|social\s+media|tr[aá]fego\s+pago|copywriter|designer\s+gr[aá]fico|"
    r"servi[cç]os\s+compartilhados|processos\s+administrativos|auxiliar\s+administrativo|assistente\s+administrativo|"
    r"assistente\s+pessoal|gerente\s+de\s+relacionamento|assessor\s+de\s+neg[oó]cios|gerente\s+industrial|auditoria|"
    r"mec[aâ]nic[oa]|eletromec[aâ]nic[oa]|enfermagem|enfermeir[oa]|m[eé]dic[oa]|paciente|hospital|odontolog|veterin[aá]ri|"
    r"engenharia\s+civil|estrutural|cypecad|arquiteto\s+urbanista|predial|pecu[aá]ria|agr[oô]nomo|"
    r"consultor\s+sap|sap\s+(?:mm|sd|fi|co|pp|basis|abap|hana|s/?4|bw|qm|pm|hr|hcm)|abap|"
    r"(?:suporte|analista)\s+sap(?!.*(?:uipath|ui\s*path|rpa))|"
    r"salesforce|servicenow|protheus|advpl|fluig|"
    r"full\s*stack|front[\s-]*end|back[\s-]*end|mobile|ios|android|flutter|react\s+native|angular|vue\.?js|node\.?js|php|ruby|golang|rust|"
    r"scrum\s+master|product\s+owner|agile\s+coach|gerente\s+de\s+amo|"
    r"machine\s+learning|mlops|deep\s+learning|"
    r"cybersecurity|seguran[cç]a\s+da\s+informa[cç][aã]o|devsecops|revis[aã]o\s+(?:independente\s+)?de\s+seguran[cç]a|"
    r"pentest|\bsoc\b|f5\s+big[\s-]*ip|fortinet|mikrotik|pfsense|"
    r"field\s+service|"
    r"engenheiro\s+devops|devops\s+s[eê]nior|devops\s+engineer|sre\s*/\s*devops|devops\s*/\s*sre|"
    r"engenheiro\s+de\s+infraestrutura\s+cloud|cloud\s+architect|arquiteto\s+cloud|"
    r"streaming|iptv|dropshipping|loja\s+virtual|e-?commerce|casas?\s+de\s+apostas|gta|mta|onu\s+gpon|carteira\s+digital|folha\s+digital|"
    r"professor(?:a)?|docente|instrutor(?:a)?\s+de\s+ensino|"
    r"revit|bim|sistemas\s+eletr[oô]nicos|projetista\s+el[eé]trico|"
    r"telemetria|qualidade\s+de\s+software|qa\s+manual|testador|"
    r"analista\s+de\s+dados|cientista\s+de\s+dados|engenheiro\s+de\s+dados|data\s+scientist|data\s+engineer|data\s+analyst|bi\b|power\s+bi"
    r")\b",
    re.IGNORECASE,
)

# 2c. Skills reais comprovadas nos CVs A e B (usadas no score de aderência)
RE_SKILLS_CV_A = re.compile(
    r"\b(uipath|ui\s*path|reframework|orchestrator|power\s+automate|power\s+apps|powerapps|"
    r"python|selenium|pandas|computer\s+vision|fortra|delphi|rest|json|queues|filas|sdd|vb\.?net)\b",
    re.IGNORECASE,
)
RE_SKILLS_CV_B = re.compile(
    r"\b(oracle|sql\s*server|pl/?sql|t-?sql|\bsql\b|flashback|jboss|tomcat|gmud|\brca\b|causa\s+raiz|"
    r"runbook|itil|grafana|zabbix|jira|kanban|glpi|mantis|rabbitmq|powershell|docker|linux|"
    r"windows\s+server|active\s+directory|microsoft\s+365|looker)\b",
    re.IGNORECASE,
)
# Requisitos pesados fora do perfil (penalizam score para evitar falsos positivos)
RE_GAPS_CRITICOS = re.compile(
    r"\b(kubernetes|\bk8s\b|\beks\b|\baks\b|ansible|jenkins|datadog|splunk|"
    r"spring\s+boot|entity\s+framework|asp\.?net|salesforce|servicenow|"
    r"f5\s+big[\s-]*ip|fortinet|mikrotik|pfsense|cisco\s+ccna)\b",
    re.IGNORECASE,
)

# 3. Sinais de vagas encerradas / proibidas / banco de talentos
RE_ENCERRADA_OU_PROIBIDA = re.compile(
    r"("
    r"banco\s+de\s+talentos|pool\s+de\s+talentos|talent\s+pool|vaga\s+perene|"
    r"exclusiv[oa]\s+(?:para\s+)?pcd|vaga\s+afirmativa\s+(?:para\s+)?pcd|extensiva\s+para\s+pessoas\s+com\s+defici[eê]ncia|"
    r"candidaturas?\s+encerradas?|inscri[cç][oõ]es\s+encerradas?|vaga\s+encerrada|"
    r"vaga\s+pausada|vaga\s+congelada|vaga\s+cancelada|vaga\s+expirada|"
    r"processo\s+seletivo\s+encerrado|n[aã]o\s+aceita\s+mais\s+candidaturas"
    r")",
    re.IGNORECASE,
)

# 4. Sinais de exterior, empresas bloqueadas, domínios bloqueados (workable/portais americanos) e idiomas estrangeiros
RE_EMPRESA_PROIBIDA = re.compile(
    r"\b(bairesdev|jobbol|jobgether)\b|applicants\.bairesdev\.com|"
    r"jobbol\.com|jobgether\.com|"
    r"workable\.com|ashbyhq\.com|myworkdayjobs\.com|bamboohr\.com|"
    r"teamtailor\.com|proxify\.io|blacksmith\.agency|procimo\.com|"
    r"playlist\.com|uberall\.com|careers\.epam\.com|kashio\.factorial\.com",
    re.IGNORECASE,
)

# Idiomas estrangeiros / exigência de Espanhol ou Inglês avançado/fluente/bilíngue
RE_IDIOMA_PROIBIDO = re.compile(
    r"("
    r"\bespanhol\b|\bspanish\b|\bespa[nñ]ol\b|"
    r"\bchin[eê]s\b|\bmandarim\b|\bfranc[eê]s\b|\balem[aã]o\b|\bitaliano\b|"
    r"\bbil[ií]ngue\b|\bbilingual\b|\btril[ií]ngue\b|\btrilingual\b|"
    r"\benglish\s+c[12]\b|\bingl[eê]s\s+c[12]\b|\bingl[eê]s\s+fluente\b|\bfluent\s+english\b|"
    r"\benglish\s+required\b|\badvanced\s+english\b|\bingl[eê]s\s+avan[cç]ado\s+obrigat[oó]rio\b|"
    r"\(english\b"
    r")",
    re.IGNORECASE,
)

RE_PALAVRAS_TITULO_EN = re.compile(
    r"\b(senior|junior|mid-level|staff|lead|principal|engineer|developer|analyst|specialist|"
    r"manager|consultant|architect|support|representative|associate|coordinator|administrator|"
    r"remote\s+work|operations|network|cybersecurity|customer|client|production|application)\b",
    re.IGNORECASE,
)
RE_PALAVRAS_TITULO_PT = re.compile(
    r"\b(analista|suporte|desenvolvedor|desenvolvedora|engenheiro|engenheira|t[eé]cnico|t[eé]cnica|"
    r"especialista|assistente|coordenador|coordenadora|gerente|sustenta[cç][aã]o|infraestrutura|"
    r"sistemas|automa[cç][aã]o|rob[oô]|cria[cç][aã]o|desenvolvimento|integra[cç][aã]o|operador|"
    r"consultor|consultora|arquiteto|arquiteta|administrador|administradora|pessoa|vaga|projeto|"
    r"para|com|em|de|da|do|dos|das|no|na|pleno|s[eê]nior|j[uú]nior)\b",
    re.IGNORECASE,
)
RE_STOPWORDS_EN = re.compile(
    r"\b(the|and|with|for|you|your|will|our|are|this|that|from|have|work|team|experience|skills|role|about|requirements|responsibilities|we|looking|join)\b",
    re.IGNORECASE,
)
RE_STOPWORDS_PT = re.compile(
    r"\b(para|com|que|uma|dos|das|voc[eê]|atua[cç][aã]o|experi[eê]ncia|requisitos|vaga|trabalho|equipe|empresa|conhecimentos|como|sobre|nosso|nossa|ser[aá]|buscamos|oportunidade)\b",
    re.IGNORECASE,
)


def vaga_em_ingles(titulo: str, descricao: str = "") -> bool:
    """Retorna True se o título ou a descrição estiverem predominantemente em inglês (não PT-BR)."""
    tit = (titulo or "").strip()
    desc = (descricao or "")[:2500]

    # 1. Título totalmente em inglês (2+ palavras inglesas de cargo e 0 palavras portuguesas)
    en_tit = len(RE_PALAVRAS_TITULO_EN.findall(tit))
    pt_tit = len(RE_PALAVRAS_TITULO_PT.findall(tit))
    if en_tit >= 2 and pt_tit == 0:
        return True

    # 2. Descrição predominantemente em inglês
    en_desc = len(RE_STOPWORDS_EN.findall(desc))
    pt_desc = len(RE_STOPWORDS_PT.findall(desc))
    if en_desc >= 6 and en_desc > pt_desc * 1.5:
        return True
    if en_tit >= 1 and pt_tit == 0 and en_desc >= 3 and pt_desc <= 1:
        return True

    return False

RE_EXTERIOR = re.compile(
    r"\b("
    r"united\s+states|u\.s\.a\.|u\.s\.|\busa\b|\beua\b|"
    r"new\s+york|california|texas|florida|chicago|seattle|san\s+francisco|austin|"
    r"canada|united\s+kingdom|\buk\b|london|germany|berlin|france|paris|spain|madrid|portugal|lisbon|"
    r"india|bangalore|mexico|argentina|colombia|chile|peru|t-mobile"
    r")\b",
    re.IGNORECASE,
)

RE_BRASIL = re.compile(
    r"\b(brasil|brazil|br|s[aã]o\s+paulo|rio\s+de\s+janeiro|minas\s+gerais|belo\s+horizonte|curitiba|porto\s+alegre|florian[oó]polis|bras[ií]lia|salvador|recife|fortaleza|campinas|barueri|sp|rj|mg|pr|sc|rs|df|ba|pe|ce|go)\b",
    re.IGNORECASE,
)

# 5. Classificação de Regime / Contrato
RE_PJ = re.compile(
    r"\b(pj|pessoa\s+jur[ií]dica|cnpj|contractor|prestador\s+de\s+servi[cç]os?|vacancy_type_legal_entity|"
    r"contrata[cç][aã]o\s+pj|regime\s+pj|contrato\s+pj|"
    r"(?:contrato|contrata[cç][aã]o|regime|modelo|vaga|formato)\s+b2b|b2b\s+contract)\b",
    re.IGNORECASE,
)
RE_COOPERADO = re.compile(
    r"\b(cooperad[oa]|cooperativa)\b",
    re.IGNORECASE,
)
RE_FREELANCER = re.compile(
    r"\b(freelancer|freela|aut[oô]nom[oa]|vacancy_type_freelancer)\b",
    re.IGNORECASE,
)
RE_TEMPORARIO = re.compile(
    r"\b(tempor[aá]ri[oa]|contrato\s+tempor[aá]rio|prazo\s+determinado|projeto\s+fechado|por\s+hora|aloca[cç][aã]o|terceirizad[oa]|vacancy_type_temporary|vacancy_type_outsource)\b",
    re.IGNORECASE,
)
RE_FLEXIVEL = re.compile(
    r"("
    r"\bclt\s*(?:ou|\/|\|)\s*pj\b|\bpj\s*(?:ou|\/|\|)\s*clt\b|"
    r"regime\s+a\s+combinar|contrata[cç][aã]o\s+flex[ií]vel|clt\s+ou\s+pessoa\s+jur[ií]dica|"
    r"modelo\s+de\s+contrata[cç][aã]o\s*:?\s*a\s+combinar"
    r")",
    re.IGNORECASE,
)
RE_CLT_FORTE = re.compile(
    r"("
    r"\bclt\b|\bc\.l\.t\.?\b|"
    r"carteira\s+assinada|registro\s+em\s+carteira|regime\s+efetivo|"
    r"efetivo\s*[-–/]\s*clt|clt\s*[-–/]\s*efetivo|"
    r"vacancy_type_effective|\befetivo\b"
    r")",
    re.IGNORECASE,
)
RE_PACOTE_CLT_FECHADO = re.compile(
    r"(?=.*\b(vt|vale[\s-]*transporte)\b)(?=.*\b(vr|vale[\s-]*refei[cç][aã]o)\b)(?=.*\b(va|vale[\s-]*alimenta[cç][aã]o|fgts|f[eé]rias\s+remuneradas|13[oº]\s+sal[aá]rio)\b)",
    re.IGNORECASE | re.DOTALL,
)

# 6. Modalidade
RE_REMOTO = re.compile(
    r"\b(remot[oa]|home\s*office|home-office|teletrabalho|trabalho\s+remoto|100%\s*remot[oa]|remote|anywhere)\b",
    re.IGNORECASE,
)
RE_HIBRIDO = re.compile(
    r"\b(h[ií]brid[oa]|hybrid|semi[\s-]*presencial)\b",
    re.IGNORECASE,
)
RE_PRESENCIAL = re.compile(
    r"(?<!n[aã]o\s)(?<!nao\s)\b(presencial|on[\s-]*site|onsite|in[\s-]*office)\b",
    re.IGNORECASE,
)


def detectar_categoria(titulo: str, descricao: str = "") -> str:
    t = remover_acentos(titulo or "").lower()
    d = remover_acentos(descricao or "").lower()
    if re.search(
        r"\b(rpa|uipath|ui\s*path|reframework|orchestrator|hiperautomacao|"
        r"automacao\s+de\s+processos|automacao\s+python|python\s+automacao|"
        r"power\s+automate|power\s*apps|blue\s*prism|automation\s+anywhere|"
        r"n8n|low[\s-]*code|scraping|robo\s+rpa)\b",
        t,
    ):
        return "RPA / UiPath"
    if re.search(r"\b(sustentacao|ams|sre|site\s+reliability)\b", t):
        return "Sustentação"
    if re.search(r"\b(suporte|support|help\s*desk|helpdesk|service\s*desk|field\s*service|atendimento\s+tecnico)\b", t):
        return "Suporte / HelpDesk"
    if re.search(r"\b(infraestrutura|infrastructure|sysadmin|sys\s*admin|noc|redes|network|cloud|devops|windows\s+server|linux|operacoes\s+de\s+ti|monitoramento|administrador\s+de\s+sistemas|administrador\s+de\s+redes)\b", t):
        return "Infraestrutura / Redes"
    # Fallback olhando descrição
    if re.search(r"\b(uipath|rpa|reframework|orchestrator|power\s+automate|power\s*apps|scraping)\b", d):
        return "RPA / UiPath"
    if re.search(r"\b(sustentacao|sre|site\s+reliability)\b", d):
        return "Sustentação"
    if re.search(r"\b(help\s*desk|service\s*desk|suporte\s+n[123])\b", d):
        return "Suporte / HelpDesk"
    if re.search(r"\b(infraestrutura|windows\s+server|active\s+directory|noc|redes|zabbix|grafana)\b", d):
        return "Infraestrutura / Redes"
    return "Sistemas / TI"


def detectar_modalidade(
    badge_modalidade: str = "",
    localizacao: str = "",
    titulo: str = "",
    descricao: str = "",
    portal: str = "",
) -> str:
    # ZERO TOLERÂNCIA: checa Híbrido ou Presencial em TODO o texto ANTES de qualquer atalho de portal
    # (inclusive em 99Freelas e Workana, pois há projetos presenciais lá!)
    tudo_curto = f"{badge_modalidade} {localizacao} {titulo} {(descricao or '')[:3000]}".strip()
    if RE_HIBRIDO.search(tudo_curto):
        return "Híbrido"
    if RE_PRESENCIAL.search(tudo_curto):
        return "Presencial"

    if portal in PORTAIS_FREELANCER or portal == "Remotar":
        return "Remoto"

    if RE_REMOTO.search(tudo_curto):
        return "Remoto"
    return "Não informado"


def classificar_vaga(
    titulo: str,
    descricao: str = "",
    localizacao: str = "",
    portal: str = "",
    badge_contrato: str = "",
    badge_modalidade: str = "",
    exigir_remoto: bool = True,
    empresa: str = "",
    url: str = "",
) -> ClassificacaoVaga:
    """
    Executa todo o pipeline de classificação:
    0. Bloqueia empresas na blacklist (ex.: BairesDev)
    1. Checa sinais de vaga encerrada/banco de talentos
    2. Checa relevância de área + bloqueia ruído
    3. Checa nacionalidade (Brasil apenas)
    4. Checa modalidade (apenas 100% Remoto)
    5. Classifica regime de contratação (rejeita CLT Puro!)
    6. Calcula categoria técnica e score_aderencia (0..100)
    """
    titulo = (titulo or "").strip()
    descricao = (descricao or "").strip()
    localizacao = (localizacao or "").strip()
    badge_contrato = (badge_contrato or "").strip()
    badge_modalidade = (badge_modalidade or "").strip()
    empresa = (empresa or "").strip()
    url = (url or "").strip()

    texto_completo = f"{badge_contrato} {titulo} {descricao}"

    # 0. Empresas explicitamente bloqueadas pelo usuário
    if RE_EMPRESA_PROIBIDA.search(f"{empresa} {url} {titulo}"):
        return ClassificacaoVaga(False, "RUIDO_AREA", "Indefinido", "Não informado", "Sistemas / TI", 0)

    # 1. Encerrada / Banco de Talentos / Pool de Talentos / Exclusiva PCD (checa também slug da URL!)
    url_slug = url.replace("-", " ").replace("/", " ")
    if RE_ENCERRADA_OU_PROIBIDA.search(f"{titulo} {url_slug} {descricao[:1500]}") or re.search(
        r"\b(pcd|afirmativa)\b", titulo, re.IGNORECASE
    ):
        return ClassificacaoVaga(False, "ENCERRADA", "Indefinido", "Não informado", "Sistemas / TI", 0)

    # 2. Anti-ruído no título (inclui bloqueio de RPA concorrente exclusivo sem UiPath/Python)
    if RE_TITULO_RUIDO.search(titulo):
        return ClassificacaoVaga(False, "RUIDO_AREA", "Indefinido", "Não informado", "Sistemas / TI", 0)
    if re.search(r"\b(blue\s*prism|automation\s+anywhere)\b", titulo, re.IGNORECASE) and not re.search(
        r"\b(uipath|ui\s*path|python)\b", f"{titulo} {descricao[:800]}", re.IGNORECASE
    ):
        return ClassificacaoVaga(False, "RUIDO_AREA", "Indefinido", "Não informado", "Sistemas / TI", 0)

    # 2b. Relevância técnica
    if portal in PORTAIS_FREELANCER:
        # Em plataformas de projetos (99Freelas/Workana), exige aderência real a RPA, Python, Low-Code, SQL ou Suporte/Sustentação
        if not RE_TERMOS_AREA.search(f"{titulo} {descricao[:800]}") and not re.search(
            r"\b(rob[oô]\s+(?:de\s+automa[cç][aã]o|rpa|em\s+python|para\s+coleta|para\s+planilha)|"
            r"automa[cç][aã]o\s+(?:de\s+processos|em\s+python|python|rpa|de\s+planilhas?|excel|web)|"
            r"python|selenium|pandas|uipath|power\s+automate|power\s*apps|sql\s+oracle|pl/?sql|t-?sql|zabbix|grafana)\b",
            f"{titulo} {descricao[:600]}",
            re.IGNORECASE,
        ):
            return ClassificacaoVaga(False, "RUIDO_AREA", "Freelancer / Autônomo", "Remoto", "Sistemas / TI", 0)
    else:
        if not RE_TERMOS_AREA.search(titulo):
            return ClassificacaoVaga(False, "RUIDO_AREA", "Indefinido", "Não informado", "Sistemas / TI", 0)

    # 3. Nacionalidade + Idioma PT-BR obrigatório (exceto quando o módulo opcional Internacional estiver habilitado)
    loc_check = f"{localizacao} {titulo} {url.replace('-', ' ')}"
    if portal != "Internacional (EN)":
        if RE_EXTERIOR.search(loc_check) and not RE_BRASIL.search(f"{localizacao} {titulo}"):
            return ClassificacaoVaga(False, "EXTERIOR", "Indefinido", "Não informado", "Sistemas / TI", 0)
        if RE_IDIOMA_PROIBIDO.search(f"{titulo} {descricao[:2500]}"):
            return ClassificacaoVaga(False, "IDIOMA", "Indefinido", "Não informado", "Sistemas / TI", 0)
        if vaga_em_ingles(titulo, descricao):
            return ClassificacaoVaga(False, "IDIOMA", "Indefinido", "Não informado", "Sistemas / TI", 0)

    # 4. Modalidade — APENAS 100% REMOTO (bloqueia Híbrido, Presencial e Não informado — checa também slug da URL!)
    modalidade = detectar_modalidade(badge_modalidade, f"{localizacao} {url_slug}", titulo, descricao, portal)
    if exigir_remoto and modalidade != "Remoto":
        return ClassificacaoVaga(False, "MODALIDADE", "Indefinido", modalidade, "Sistemas / TI", 0)

    # 5. Classificação Rigorosa de Contratação
    badge_lower = badge_contrato.lower()
    is_freela_portal = portal in PORTAIS_FREELANCER
    is_vagaspj = portal == "VagasPJ"

    tem_flexivel = bool(RE_FLEXIVEL.search(texto_completo))
    tem_pj = is_vagaspj or bool(RE_PJ.search(texto_completo))
    tem_cooperado = bool(RE_COOPERADO.search(texto_completo))
    tem_freela = is_freela_portal or bool(RE_FREELANCER.search(texto_completo))
    tem_temp = bool(RE_TEMPORARIO.search(texto_completo))
    tem_qualquer_nao_clt = tem_pj or tem_cooperado or tem_freela or tem_temp

    tem_clt_badge = bool(RE_CLT_FORTE.search(badge_lower))
    tem_clt_texto = bool(RE_CLT_FORTE.search(f"{titulo} {descricao}")) or bool(
        RE_PACOTE_CLT_FECHADO.search(descricao)
    )
    tem_clt = tem_clt_badge or tem_clt_texto

    if tem_flexivel or (tem_clt and tem_qualquer_nao_clt):
        tipo_contrato = "CLT ou PJ"
    elif tem_pj:
        tipo_contrato = "PJ"
    elif tem_cooperado:
        tipo_contrato = "Cooperado"
    elif tem_freela:
        tipo_contrato = "Freelancer / Autônomo"
    elif tem_temp:
        tipo_contrato = "Temporário"
    elif tem_clt:
        # CLT PURO -> DESCARTAR AUTOMATICAMENTE!
        return ClassificacaoVaga(False, "CLT_PURO", "CLT Puro", modalidade, "Sistemas / TI", 0)
    else:
        # Sem menção clara a CLT nem a PJ:
        # Aceita como "Indefinido" apenas em portais de nicho PJ/Freela/Tech (Fase 4);
        # em portais generalistas majoritariamente CLT (Catho, InfoJobs, Vagas.com), descarta como provável CLT.
        if portal in PORTAIS_NICHO_PJ_TECH:
            tipo_contrato = "Indefinido"
        else:
            return ClassificacaoVaga(False, "CLT_PURO", "CLT Provável (Portal Geral)", modalidade, "Sistemas / TI", 0)

    # 6. Categoria e Score de Aderência (0..100) — calibrado para CVs A (RPA) e B (Sustentação/SRE)
    categoria = detectar_categoria(titulo, descricao)

    base_regime = {
        "PJ": 38,
        "Cooperado": 36,
        "Freelancer / Autônomo": 34,
        "Temporário": 32,
        "CLT ou PJ": 24,
        "Indefinido": 12,
    }.get(tipo_contrato, 12)

    bonus_area = {
        "RPA / UiPath": 32,
        "Sustentação": 30,
        "Suporte / HelpDesk": 18,
        "Infraestrutura / Redes": 14,
        "Sistemas / TI": 10,
    }.get(categoria, 10)

    texto_eval = f"{titulo} {descricao[:3000]}"
    hits_a = {m.group(0).lower() for m in RE_SKILLS_CV_A.finditer(texto_eval)}
    hits_b = {m.group(0).lower() for m in RE_SKILLS_CV_B.finditer(texto_eval)}
    if re.search(r"\b(rpa|uipath|ui\s*path)\b", texto_eval, re.IGNORECASE) and re.search(r"\bsap\b", texto_eval, re.IGNORECASE):
        hits_a.add("sap")
    total_hits = len(hits_a | hits_b)

    # Bônus por aderência real às skills comprovadas nos CVs A e B (até +24 pts)
    bonus_extra = min(24, total_hits * 4)

    # Bônus adicional se citar o núcleo mais forte (UiPath/REFramework ou Sustentação Oracle/SQL)
    if re.search(r"\b(uipath|reframework|orchestrator|sustenta[cç][aã]o\s+rpa)\b", texto_eval, re.IGNORECASE):
        bonus_extra += 6
    if modalidade == "Remoto":
        bonus_extra += 6

    # Ajuste de senioridade (foco Pleno/Sênior/Líder; aceita Service Desk N1/N2; evita falso match de 'PL/SQL')
    if re.search(r"\b(s[eê]nior|pleno|especialista|l[ií]der|sr\.?|pl\.?(?!/sql))\b", titulo, re.IGNORECASE):
        bonus_extra += 4
    elif re.search(r"\b(j[uú]nior|jr\.?)\b", titulo, re.IGNORECASE) and not re.search(
        r"\b(service\s*desk|help\s*desk|suporte)\b", titulo, re.IGNORECASE
    ):
        bonus_extra -= 10

    # Penalidade por requisitos pesados ausentes dos CVs (evita falsos positivos no topo)
    gaps = {m.group(0).lower() for m in RE_GAPS_CRITICOS.finditer(texto_eval)}
    if gaps:
        bonus_extra -= min(30, len(gaps) * 8)

    score = max(0, min(100, base_regime + bonus_area + bonus_extra))

    return ClassificacaoVaga(
        aprovada=True,
        motivo_rejeicao="",
        tipo_contrato=tipo_contrato,
        modalidade=modalidade,
        categoria=categoria,
        score_aderencia=score,
    )
