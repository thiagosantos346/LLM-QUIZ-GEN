// SPDX-License-Identifier: AGPL-3.0-only

import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AlternativeSet, ExamQuestion } from "@/domain";
import { InMemoryExamQuestionRepository } from "@/infrastructure";
import { BootstrapBanner } from "@/presentation";

describe("Architecture & Environment Smoke Test", () => {
  it("resolves @/ aliases across Clean Architecture layers", async () => {
    const repository = new InMemoryExamQuestionRepository([], { latencyMs: 0 });

    const sampleQuestion = ExamQuestion.create({
      id: "q-smoke-1",
      organ: "TCE-GO",
      role: "Auditor",
      board: "FCC",
      year: 2024,
      discipline: "Controle Externo",
      topicIds: ["cf-ce"],
      statement: "Assinale a alternativa correta sobre o controle externo.",
      alternatives: AlternativeSet.create([
        { letter: "A", text: "Alternativa correta" },
        { letter: "B", text: "Alternativa incorreta" },
      ]),
      answer: "A",
      status: "extracted",
      explanation: "Fundamentação baseada na Constituição Estadual.",
    });

    await repository.save(sampleQuestion);
    const saved = await repository.findById("q-smoke-1");

    expect(saved).not.toBeNull();
    expect(saved?.organ).toBe("TCE-GO");
  });

  it("renders presentation components in jsdom", () => {
    render(React.createElement(BootstrapBanner, { examTarget: "TCE-GO" }));

    expect(
      screen.getByRole("heading", { name: /Engenharia de Questões e Simulados/i })
    ).toBeInTheDocument();
    expect(screen.getByText(/TCE-GO/i)).toBeInTheDocument();
  });
});
