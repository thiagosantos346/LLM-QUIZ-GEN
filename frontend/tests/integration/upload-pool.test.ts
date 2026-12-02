// SPDX-License-Identifier: AGPL-3.0-only

import { describe, expect, it, vi } from "vitest";
import {
  HttpDocumentVaultGateway,
  type UploadPoolFailure,
  type UploadPoolProgress,
} from "@/infrastructure";

describe("HttpDocumentVaultGateway HTTP Connection Pool (100+ files stress test)", () => {
  it("uploads 120 PDFs using 1-file-per-request pool (concurrency=4), retries transient errors, and isolates bad files", async () => {
    const TOTAL = 120;
    const files = Array.from({ length: TOTAL }, (_, idx) => {
      const num = String(idx + 1).padStart(3, "0");
      const kind = idx % 2 === 0 ? "prova" : "gabarito";
      return new File([`%PDF-1.4 payload-${num}`], `${kind}_${num}.pdf`, {
        type: "application/pdf",
      });
    });

    let inFlight = 0;
    let maxInFlight = 0;
    let totalRequests = 0;
    let retryHitFor10 = 0;

    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      totalRequests += 1;
      inFlight += 1;
      maxInFlight = Math.max(maxInFlight, inFlight);

      try {
        const form = init?.body as FormData;
        const sentFiles = form.getAll("files");
        expect(sentFiles).toHaveLength(1);
        const file = sentFiles[0] as File;

        // Simulate small network latency so workers overlap concurrently
        await new Promise((resolve) => setTimeout(resolve, 2));

        // Simulate transient 503 error on first attempt for file #010
        if (file.name === "gabarito_010.pdf" && retryHitFor10 === 0) {
          retryHitFor10 += 1;
          return new Response(JSON.stringify({ detail: "Temporary overload" }), { status: 503 });
        }

        // Simulate permanent 400 error for corrupted file #050
        if (file.name === "gabarito_050.pdf") {
          return new Response(JSON.stringify({ detail: "PDF corrompido" }), { status: 400 });
        }

        return new Response(
          JSON.stringify([
            {
              id: `doc-${file.name}`,
              filename: file.name,
              sha256: `sha-${file.name}`,
              page_count: 5,
              detected_kind: file.name.startsWith("gabarito") ? "ANSWER_KEY" : "EXAM",
              extracted_header_summary: `Header ${file.name}`,
              pair_id: null,
              status: "UPLOADED",
              created_at: "2026-12-02T09:40:00Z",
            },
          ]),
          { status: 201 }
        );
      } finally {
        inFlight -= 1;
      }
    });

    const gateway = new HttpDocumentVaultGateway({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const progressEvents: UploadPoolProgress[] = [];
    const failures: UploadPoolFailure[] = [];

    const uploaded = await gateway.uploadDocuments(files, {
      concurrency: 4,
      retries: 2,
      retryDelayMs: 0,
      onProgress: (p) => progressEvents.push(p),
      onFileError: (f) => failures.push(f),
    });

    // 119 succeeded (including #010 after retry) and 1 isolated failure (#050)
    expect(uploaded).toHaveLength(119);
    expect(failures).toHaveLength(1);
    expect(failures[0]?.filename).toBe("gabarito_050.pdf");

    // 120 files + 1 retry for #010 = 121 individual HTTP requests (never bundled)
    expect(totalRequests).toBe(121);
    expect(retryHitFor10).toBe(1);

    // Concurrency pool bounded strictly at <= 4 and actually parallel (>= 2)
    expect(maxInFlight).toBeLessThanOrEqual(4);
    expect(maxInFlight).toBeGreaterThanOrEqual(2);

    // Progress tracked from 1 to 120 (100%)
    expect(progressEvents).toHaveLength(TOTAL);
    expect(progressEvents.at(-1)?.completed).toBe(TOTAL);
    expect(progressEvents.at(-1)?.percent).toBe(100);
    expect(progressEvents.at(-1)?.failed).toBe(1);
  });
});
