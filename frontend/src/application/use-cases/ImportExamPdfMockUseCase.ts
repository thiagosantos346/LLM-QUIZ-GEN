// SPDX-License-Identifier: AGPL-3.0-only

import type { ExamQuestion, IQuestionRepository } from "@/domain";
import type { IExamPdfExtractor, PdfExtractionProgress } from "../ports";

export class ImportExamPdfMockUseCase {
  constructor(
    private readonly extractor: IExamPdfExtractor,
    private readonly questions: IQuestionRepository
  ) {}

  async execute(
    fileName: string,
    onProgress: (p: PdfExtractionProgress) => void = () => undefined
  ): Promise<readonly ExamQuestion[]> {
    if (!/\.pdf$/i.test(fileName.trim())) throw new Error("Only PDF files can be imported.");
    const extracted = await this.extractor.extract(fileName, onProgress);
    for (const q of extracted) await this.questions.save(q);
    return extracted;
  }
}
