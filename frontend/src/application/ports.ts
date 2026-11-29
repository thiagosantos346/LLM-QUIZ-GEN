// SPDX-License-Identifier: AGPL-3.0-only

import type { ExamQuestion } from "@/domain";

export interface PdfExtractionProgress {
  readonly percent: number;
  readonly stage: string;
}

/** Port: agnostic extraction of exam PDFs (mocked in Stage 1). */
export interface IExamPdfExtractor {
  extract(
    fileName: string,
    onProgress: (p: PdfExtractionProgress) => void
  ): Promise<readonly ExamQuestion[]>;
}
