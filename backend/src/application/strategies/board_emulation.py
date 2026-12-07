# SPDX-License-Identifier: AGPL-3.0-only
"""Strategy Pattern for structural exam-board emulation without content contamination."""

from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod

from src.domain import ExtractedQuestion, IQuestionRepository

_WORD_RE = re.compile(r"[a-z0-9]{4,}")


def _keywords(text: str) -> set[str]:
    nfd = unicodedata.normalize("NFD", text)
    ascii_lower = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()
    return set(_WORD_RE.findall(ascii_lower))


def _is_different_topic(question: ExtractedQuestion, target_topic: str) -> bool:
    topic_words = _keywords(target_topic)
    if not topic_words:
        return True
    q_words = _keywords(question.statement.raw)
    overlap = topic_words & q_words
    return len(overlap) / len(topic_words) < 0.35


class IBoardEmulationStrategy(ABC):
    """Strategy interface for board-specific structural style emulation."""

    board_id: str
    display_name: str
    alternative_count: int = 5

    @abstractmethod
    def style_directives(self) -> list[str]: ...

    def select_style_few_shots(
        self,
        repository: IQuestionRepository,
        target_topic: str,
        limit: int = 3,
    ) -> list[str]:
        """Selects up to `limit` real questions of this board from OTHER topics (style only)."""
        candidates = repository.list_all(board=self.board_id)
        examples: list[str] = []
        for q in candidates:
            if not _is_different_topic(q, target_topic):
                continue
            alts = " | ".join(f"{k}) {v}" for k, v in q.alternatives.to_dict().items())
            examples.append(f"Enunciado: {q.statement.raw}\nAlternativas: {alts}")
            if len(examples) >= limit:
                break
        return examples

    def build_system_prompt(
        self,
        *,
        topic: str,
        bloom_level: str,
        quantity: int,
        style_few_shots: list[str],
    ) -> str:
        directives = "\n".join(f"- {d}" for d in self.style_directives())
        few_shot_block = (
            "\n\nExemplos APENAS de estilo estrutural (NÃO copie o conteúdo):\n"
            + "\n---\n".join(style_few_shots)
            if style_few_shots
            else ""
        )
        return (
            f"Você é um elaborador sênior de questões de concurso público da banca "
            f"{self.display_name}.\n"
            f"Tema-alvo: {topic}.\n"
            f"Nível cognitivo de Bloom: {bloom_level}.\n"
            f"Gere exatamente {quantity} questão(ões) inédita(s) e bem estruturada(s) com "
            f"{self.alternative_count} alternativas.\n"
            "Use EXCLUSIVAMENTE as Fontes Teóricas fornecidas como base factual "
            "(sem inventar artigos ou normas).\n\n"
            "PADRÃO DE QUALIDADE E ORGANIZAÇÃO (estilo caderno TCE-GO-2027):\n"
            "- Enunciado rico, contextualizado e sem simplismos: construa uma situação-problema "
            "realista, estudo de caso técnico, proposições numeradas (1., 2., 3. ou I, II, III) "
            "ou problema quantitativo/lógico com comando final inequívoco.\n"
            "- Notação matemática e símbolos em KaTeX/LaTeX obrigatório: use `$...$` inline "
            "(ex.: `$K = \\frac{2^{20} + 2^{18}}{2^{19} - 2^{17}}$`, `$p \\rightarrow q$`, "
            "`$\\neg p \\land q$`, `$x \\le 10$`, `$A \\cap B = \\emptyset$`) e `$$...$$` em "
            "bloco para equações principais. NUNCA use `\\centernot` (use `\\not`) e NUNCA "
            "envolva valores monetários (`R$ 1.500,00`) em `$...$`.\n"
            "- Alternativas homogêneas em extensão e estrutura sintática: distratores "
            "tecnicamente plausíveis (inversão de causa/efeito, troca de exceção, erro de "
            "cálculo típico ou generalização indevida), evitando pistas gramaticais.\n"
            "- Justificativa pedagógica detalhada: em `evidence_quote`, apresente a resolução "
            "passo a passo e o fundamento; em `distractor_diagnostics`, explique objetivamente "
            "o erro de CADA alternativa incorreta.\n\n"
            f"Diretrizes da banca {self.display_name}:\n{directives}{few_shot_block}"
        )


class FccEmulationStrategy(IBoardEmulationStrategy):
    board_id = "FCC"
    display_name = "FCC"

    def style_directives(self) -> list[str]:
        return [
            "Enunciado formal, técnico e objetivo.",
            "Cobrança precisa de texto normativo ou doutrina.",
            "Cinco alternativas (A-E) com extensão homogênea.",
        ]


class FgvEmulationStrategy(IBoardEmulationStrategy):
    board_id = "FGV"
    display_name = "FGV"

    def style_directives(self) -> list[str]:
        return [
            "Enunciado contextualizado em situação-problema prática.",
            "Exige aplicação e análise, evitando decoreba literal.",
            "Cinco alternativas (A-E) plausíveis e equilibradas.",
        ]


class CebraspeEmulationStrategy(IBoardEmulationStrategy):
    board_id = "CEBRASPE"
    display_name = "CEBRASPE"
    alternative_count = 2

    def style_directives(self) -> list[str]:
        return [
            "Item de julgamento Certo/Errado sobre assertiva única.",
            "Duas alternativas: A) Certo e B) Errado.",
            "Assertivas erradas alteram conceito ou exceção específica.",
        ]


class VerbenaEmulationStrategy(IBoardEmulationStrategy):
    board_id = "VERBENA"
    display_name = "Instituto Verbena"
    alternative_count = 4

    def style_directives(self) -> list[str]:
        return [
            "Enunciado direto de média extensão.",
            "Quatro alternativas (A-D).",
        ]


class EnemEmulationStrategy(IBoardEmulationStrategy):
    board_id = "ENEM"
    display_name = "ENEM"

    def style_directives(self) -> list[str]:
        return [
            "Texto-base contextualizado seguido de comando claro.",
            "Cinco alternativas (A-E) homogêneas em extensão.",
        ]


class BoardEmulationRegistry:
    def __init__(self) -> None:
        strategies: list[IBoardEmulationStrategy] = [
            FccEmulationStrategy(),
            FgvEmulationStrategy(),
            CebraspeEmulationStrategy(),
            VerbenaEmulationStrategy(),
            EnemEmulationStrategy(),
        ]
        self._map = {s.board_id.upper(): s for s in strategies}

    def get(self, board_id: str) -> IBoardEmulationStrategy:
        key = board_id.strip().upper()
        if key == "INSTITUTO VERBENA":
            key = "VERBENA"
        return self._map.get(key, FccEmulationStrategy())
