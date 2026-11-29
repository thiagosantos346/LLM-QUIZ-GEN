// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HttpRagCuratorGateway } from "@/infrastructure";
import { QuestionExplorer } from "@/presentation/components/workspace/QuestionExplorer";
import { seedQuestions } from "../fixtures/seed";

describe("HttpRagCuratorGateway & Pyramid badge", () => {
  it("parses /api/v1/rag/match-syllabus and falls back to null when offline", async () => {
    const okFetch = vi.fn(async () =>
      new Response(
        JSON.stringify([
          {
            question_uid: "q-1",
            overall_score: 0.18,
            vector_score: 0.65,
            lexical_score: 12.4,
            matched_topics: [
              { topic_id: "t1", title: "COBIT 2019", score: 0.04 },
              { topic_id: "t2", title: "Lei 14.133", score: 0.04 },
            ],
            is_pyramid_question: true,
          },
        ]),
        { status: 200 }
      )
    );
    const gw = new HttpRagCuratorGateway({ fetchImpl: okFetch as unknown as typeof fetch });
    const map = await gw.matchSyllabus([{ topic_id: "t1", title: "COBIT 2019" }]);
    expect(map?.get("q-1")?.is_pyramid_question).toBe(true);
    expect(map?.get("q-1")?.matched_topics).toHaveLength(2);

    const offline = new HttpRagCuratorGateway({
      fetchImpl: vi.fn(async () => {
        throw new Error("offline");
      }) as unknown as typeof fetch,
    });
    expect(await offline.matchSyllabus([{ topic_id: "t1", title: "COBIT 2019" }])).toBeNull();
  });

  it("renders Pirâmide badge in QuestionExplorer when a question covers >= 2 topics", () => {
    const q = seedQuestions().find((item) => item.id === "fgv-2023-rl-3")!;
    render(
      <QuestionExplorer
        matches={[{ question: q, adherence: 1, matchedTopicIds: ["rl-prob", "rl-calc"] }]}
        loading={false}
        selectedForAudit={null}
        onAudit={() => undefined}
      />
    );
    expect(screen.getByTestId("pyramid-badge-fgv-2023-rl-3")).toHaveTextContent("Pirâmide (2 tópicos)");
  });
});
