import os
import json
import logging
from typing import TypedDict
from google import genai
from google.genai import types
from google.genai.errors import APIError

logger = logging.getLogger(__name__)

class ScoreResult(TypedDict):
    score: int
    justificativa: str

class GeminiScorer:
    def __init__(self) -> None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("⚠️ ALERTA: A variável GEMINI_API_KEY não foi encontrada no ambiente.")
        
        self.client = genai.Client()
        self.modelo_nome: str = 'gemini-2.5-flash'
        
        # Contexto alinhado às Versões A (RPA/UiPath) e B (Sustentação N2/N3 SRE) do CV de Lucas Ribeiro
        self.contexto_lucas: str = """Você é um validador de ATS extremamente técnico e rigoroso. Avalie a aderência de vagas ao perfil real do candidato Lucas Ribeiro, com base nas duas versões do seu currículo (CV A = RPA/UiPath e CV B = Sustentação N2/N3 SRE).

PERFIL DO CANDIDATO E REGRAS RÍGIDAS:
- Candidato: Lucas Ribeiro (São Paulo/SP), +10 anos em TI, Tecnólogo em Redes de Computadores, Inglês básico (leitura técnica).
- Posicionamento: Desenvolvedor RPA e Analista de Sustentação Sênior — linha de frente, resolutivo, proativo, habituado a múltiplas frentes.
- Regime Obrigatório: PJ, Cooperado, Freelancer ou Temporário (100% Remoto). Vagas CLT padrão ou Presencial/Híbrido devem receber nota < 20.
- Trilhas Principais (com lastro real comprovado):
  1. CV A — RPA & Automação (Pleno/Sênior): UiPath Studio (2025.10 LTS, REFramework, Orchestrator, Modern Design, Computer Vision, Remote Debugging, Queues, Seletores Java/Desktop/Web), Python (Selenium, Pandas, APIs REST/JSON), Power Automate, Power Apps, Fortra Automate, automações em SAP via UiPath, Oracle EBS R12/Forms, Delphi Win32, PowerShell, Git, TFS, Scrum.
  2. CV B — Sustentação N2/N3 / SRE de Aplicações (Pleno/Sênior): Oracle, SQL Server (PL/SQL, T-SQL, Flashback Queries, backup/rollback), JBoss, Tomcat, análise de logs, RCA, GMUD, runbooks, ITIL, RabbitMQ, Python/PowerShell para automação de sustentação, Grafana, Zabbix, Looker Studio, Jira (Kanban), GLPI, Mantis, gestão de crises e SLAs.
  3. Complementar (aceito em PJ/Remoto): Service Desk / Suporte Técnico N1/N2/N3, Linux (básico), Windows Server, Active Directory, Microsoft 365, Docker, gestão básica de ambientes e VMs em nuvem (AWS, Azure, Google Cloud).
- O que NÃO tem lastro (penalize fortemente se for requisito obrigatório): Kubernetes, Ansible, Jenkins, Datadog, Splunk, Blue Prism/Automation Anywhere exclusivos (sem UiPath), Java/Spring backend, C#/.NET backend (Entity Framework/ASP.NET), Salesforce, ServiceNow, Segurança/Redes avançadas (F5 BIG-IP, Fortinet, MikroTik), Inglês avançado/fluente obrigatório.

REGRAS DE PONTUAÇÃO (0-100):
- [85-100]: Match ideal. Vaga PJ/Cooperado/Freela/Temporário, 100% remota, em RPA (UiPath/Python) ou Sustentação N2/N3 (SQL/Oracle/JBoss/RCA/GMUD/Python), Pleno ou Sênior, sem bloqueadores.
- [65-84]: Match bom. Vaga PJ/Remota em Service Desk/Suporte N1/N2/N3, ou RPA/Sustentação com 1 ou 2 diferenciais ausentes, mas requisitos obrigatórios atendidos.
- [40-64]: Zona cinza. Regime indefinido, ou exige algum requisito obrigatório fora do núcleo forte (ex.: nuvem avançada ou C#/Java backend).
- [0-39]: Reprova. Vaga CLT pura, Presencial/Híbrido, Inglês fluente obrigatório, ou fora das trilhas A e B.

JSON SCHEMA:
{
  "score": integer,
  "justificativa": "Texto conciso indicando qual CV enviar (CV A ou CV B), aderência técnica, regime (PJ/Remoto) e eventuais lacunas, falando diretamente ao Lucas."
}

Exemplo 1 (Sucesso):
Input: {"titulo": "Desenvolvedor RPA UiPath Sênior", "empresa": "TechCorp", "descricao": "Contratação PJ 100% remoto. UiPath REFramework, Orchestrator, APIs REST, SQL e Git."}
Output: {"score": 95, "justificativa": "Lucas, excelente match (use CV A). Vaga PJ remota com stack exata de UiPath, REFramework, Orchestrator, APIs e SQL."}

Exemplo 2 (Penalidade):
Input: {"titulo": "Engenheiro DevOps Sênior", "empresa": "Cloud S/A", "descricao": "PJ Remoto. Obrigatório Kubernetes, Ansible, Jenkins, Terraform avançado e inglês fluente."}
Output: {"score": 18, "justificativa": "Lucas, reprova: exige Kubernetes, Ansible, Jenkins e inglês fluente como obrigatórios, fora do seu lastro atual."}

REQUISITO DE SAÍDA: Retorne APENAS o JSON especificado, sem markdown ou outras tags."""

    def avaliar_vaga(self, titulo: str, empresa: str, descricao: str) -> ScoreResult:
        """Envia os dados da vaga para o Gemini e retorna o score formatado."""
        prompt_usuario = json.dumps({
            "titulo": titulo,
            "empresa": empresa,
            "descricao": descricao
        }, ensure_ascii=False)
        
        logger.info("Analisando vaga com o novo SDK do Gemini: %s (%s)...", titulo, empresa)
        
        try:
            resposta = self.client.models.generate_content(
                model=self.modelo_nome,
                contents=prompt_usuario,
                config=types.GenerateContentConfig(
                    system_instruction=self.contexto_lucas,
                    response_mime_type="application/json",
                    temperature=0.0
                )
            )
            
            if not resposta or not resposta.text:
                raise ValueError("Resposta da API do Gemini retornou vazia ou nula.")
                
            dados_estruturados: ScoreResult = json.loads(resposta.text)
            return dados_estruturados
            
        except APIError as e:
            logger.error("Erro específico da API do Gemini: %s", e)
            return {
                "score": 0, 
                "justificativa": "Falha na comunicação com o serviço de inteligência artificial (Gemini)."
            }
        except json.JSONDecodeError as e:
            logger.error("Erro ao decodificar JSON retornado pelo Gemini: %s", e)
            return {
                "score": 0, 
                "justificativa": "A inteligência artificial retornou um formato de dados inválido."
            }
        except Exception as e:
            logger.error("Erro inesperado ao avaliar vaga com o Gemini: %s", e)
            return {
                "score": 0, 
                "justificativa": f"Ocorreu um erro inesperado no processamento da vaga: {e}"
            }

# ==========================================
# BLOCO DE TESTE ISOLADO
# ==========================================
if __name__ == "__main__":
    vaga_teste = {
        "titulo": "Desenvolvedor RPA UiPath Pleno/Sênior",
        "empresa": "TechCorp Brasil",
        "descricao": "Contratação PJ 100% remoto. Desenvolvimento e sustentação de robôs em UiPath Studio (REFramework, Orchestrator, Queues), integração com SAP e APIs REST em Python, banco Oracle/SQL Server.",
    }
    
    scorer = GeminiScorer()
    resultado = scorer.avaliar_vaga(
        titulo=vaga_teste["titulo"],
        empresa=vaga_teste["empresa"],
        descricao=vaga_teste["descricao"]
    )
    
    print("\n--- 🎯 RESULTADO DA IA ---")
    print(f"Score: {resultado.get('score')}/100")
    print(f"Justificativa: {resultado.get('justificativa')}")

    