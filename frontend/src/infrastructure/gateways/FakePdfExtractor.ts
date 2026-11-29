// SPDX-License-Identifier: AGPL-3.0-only

import type { ExamQuestion } from "@/domain";
import type { IExamPdfExtractor, PdfExtractionProgress } from "@/application";
import { delay } from "../delay";
import { seedQuestions } from "../fixtures/seed";

const STAGES = ["Lendo PDF", "Detectando questões", "Extraindo gabarito", "Recortando imagens", "Estruturando LaTeX"];

export class FakePdfExtractor implements IExamPdfExtractor {
  constructor(private readonly stepLatencyMs = 300) {}

  async extract(fileName: string, onProgress: (p: PdfExtractionProgress) => void): Promise<readonly ExamQuestion[]> {
    for (let i = 0; i < STAGES.length; i++) {
      await delay(this.stepLatencyMs);
      onProgress({ percent: Math.round(((i + 1) / STAGES.length) * 100), stage: STAGES[i]! });
    }
    const stamp = Math.abs([...fileName].reduce((h, c) => (h * 31 + c.charCodeAt(0)) | 0, 7)).toString(36);
    return seedQuestions()
      .filter((q) => q.origin === "real")
      .slice(0, 2)
      .map((q, i) => q.with({ id: `import-${stamp}-${i}`, status: "extracted" }));
  }
}
