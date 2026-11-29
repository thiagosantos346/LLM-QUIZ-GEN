// SPDX-License-Identifier: AGPL-3.0-only

import { AlternativeSet, ExamQuestion } from "@/domain";
import type { IExamPdfExtractor, PdfExtractionProgress } from "@/application";
import { delay } from "../delay";

const STAGES = ["Lendo PDF", "Detectando questões", "Extraindo gabarito", "Recortando imagens", "Estruturando LaTeX"];

export class FakePdfExtractor implements IExamPdfExtractor {
  constructor(private readonly stepLatencyMs = 0) {}

  async extract(fileName: string, onProgress: (p: PdfExtractionProgress) => void): Promise<readonly ExamQuestion[]> {
    for (let i = 0; i < STAGES.length; i++) {
      await delay(this.stepLatencyMs);
      onProgress({ percent: Math.round(((i + 1) / STAGES.length) * 100), stage: STAGES[i]! });
    }
    const stamp = Math.abs([...fileName].reduce((h, c) => (h * 31 + c.charCodeAt(0)) | 0, 7)).toString(36);
    return [1, 2].map((num) =>
      ExamQuestion.create({
        id: `import-${stamp}-${num}`,
        board: "FCC",
        year: 2024,
        organ: "Concurso",
        role: "Cargo Geral",
        discipline: "Extraída (PDF)",
        topicIds: [],
        statement: `Questão extraída ${num} do arquivo ${fileName}.`,
        alternatives: AlternativeSet.create([
          { letter: "A", text: "Alternativa A" },
          { letter: "B", text: "Alternativa B" },
        ]),
        answer: "A",
        status: "extracted",
      })
    );
  }
}
