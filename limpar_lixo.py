"""
Higienizador e reclassificador do banco_vagas.db usando o pipeline oficial
(core.contract_classifier.classificar_vaga) alinhado aos CVs A (RPA/UiPath)
e B (Sustentação N2/N3 SRE).

Preserva 100% das vagas marcadas como 'Candidatado'.
"""

import sqlite3
from core.contract_classifier import classificar_vaga


def limpar_banco(db_path: str = "banco_vagas.db", remover_reprovadas: bool = False) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT ID_Vaga, Titulo, Empresa, Localizacao, Descricao, Portal, Status, Tipo_Contrato, Modalidade
        FROM vagas
        WHERE Status NOT IN ('Candidatado', 'Descartada', 'Encerrada')
        """
    )
    vagas = cursor.fetchall()

    atualizadas = 0
    descartadas = 0
    motivos: dict[str, int] = {}

    for row in vagas:
        badge_ct = row["Tipo_Contrato"] or ""
        if badge_ct == "Indefinido":
            badge_ct = ""
        badge_mod = row["Modalidade"] or ""
        if badge_mod == "Não informado":
            badge_mod = ""

        res = classificar_vaga(
            titulo=row["Titulo"] or "",
            descricao=row["Descricao"] or "",
            localizacao=row["Localizacao"] or "",
            portal=row["Portal"] or "",
            badge_contrato=badge_ct,
            badge_modalidade=badge_mod,
            exigir_remoto=True,
            empresa=row["Empresa"] or "",
            url=row["ID_Vaga"] or "",
        )
        if not res.aprovada:
            motivos[res.motivo_rejeicao] = motivos.get(res.motivo_rejeicao, 0) + 1
            if remover_reprovadas:
                cursor.execute("DELETE FROM vagas WHERE ID_Vaga = ?", (row["ID_Vaga"],))
            else:
                cursor.execute(
                    "UPDATE vagas SET Status = 'Descartada', Score_Aderencia = 0 WHERE ID_Vaga = ?",
                    (row["ID_Vaga"],),
                )
            descartadas += 1
        else:
            cursor.execute(
                """
                UPDATE vagas
                SET Tipo_Contrato = ?, Modalidade = ?, Categoria = ?, Score_Aderencia = ?
                WHERE ID_Vaga = ?
                """,
                (res.tipo_contrato, res.modalidade, res.categoria, res.score_aderencia, row["ID_Vaga"]),
            )
            atualizadas += 1

    conn.commit()
    conn.close()
    resumo = {"analisadas": len(vagas), "aprovadas_atualizadas": atualizadas, "descartadas": descartadas, "motivos": motivos}
    print(f"Reclassificação concluída: {resumo}")
    return resumo


if __name__ == "__main__":
    limpar_banco(remover_reprovadas=False)
