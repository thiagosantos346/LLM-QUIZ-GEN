// SPDX-License-Identifier: AGPL-3.0-only

import React from "react";
import { render, screen } from "@testing-library/react";
import { defineFeature, loadFeature } from "jest-cucumber";
import { expect } from "vitest";
import { AlternativeSet, ExamQuestion } from "@/domain";
import { InMemoryExamQuestionRepository } from "@/infrastructure";
import { BootstrapBanner } from "@/presentation";

const feature = loadFeature("./tests/bdd/bootstrap.feature");

defineFeature(feature, (test) => {
  test("Registro de questão e renderização inicial do banner", ({
    given,
    when,
    then,
  }) => {
    let repository: InMemoryExamQuestionRepository;
    let registeredId: string;

    given(
      "que o repositório em memória e o caso de uso de registro estão configurados",
      () => {
        repository = new InMemoryExamQuestionRepository([], { latencyMs: 0 });
      }
    );

    when(
      /^registro uma questão válida para o certame "([^"]*)" e renderizo o banner inicial$/,
      async (examTarget: string) => {
        const question = ExamQuestion.create({
          id: "q-bdd-1",
          organ: examTarget,
          role: "Auditor",
          board: "Cebraspe",
          year: 2024,
          discipline: "Direito Administrativo",
          topicIds: ["da-atos"],
          statement: "O ato administrativo goza de presunção relativa de legitimidade.",
          alternatives: AlternativeSet.create([
            { letter: "A", text: "Certo" },
            { letter: "B", text: "Errado" },
          ]),
          answer: "A",
          status: "extracted",
          explanation: "Presunção juris tantum conforme doutrina majoritária.",
        });

        await repository.save(question);
        registeredId = question.id;
        render(React.createElement(BootstrapBanner, { examTarget }));
      }
    );

    then(
      /^a questão deve ser persistida no repositório e o certame "([^"]*)" deve estar visível na tela$/,
      async (examTarget: string) => {
        const persisted = await repository.findById(registeredId);
        expect(persisted).not.toBeNull();
        expect(persisted?.organ).toBe(examTarget);
        expect(screen.getByText(examTarget)).toBeInTheDocument();
      }
    );
  });
});
