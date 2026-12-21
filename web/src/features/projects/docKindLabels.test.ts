/** 문서 종류 이름은 한 곳에서 — 웹 기능 등록(docKinds)의 이름이 서버 공용 표(`domain/models/project.DOC_KIND_LABEL`)와 같은지.
 *  서버 표는 시험 표 tests/fixtures/doc_kind_labels.json 으로 옮겨 두고, 서버 시험(tests/domain/test_doc_kind_labels.py)이
 *  그 표가 서버 표와 같은지 본다. 이름이 다르면 과제 폴더(웹 이름)와 사용 실적·공유 패널(서버 이름)이 다르게 보인다. */
import table from "../../../../tests/fixtures/doc_kind_labels.json";
import { registry } from "@/app/registry";

const LABELS: Record<string, string> = table.labels;

describe("문서 종류 이름", () => {
  it("기능 등록의 docKinds 이름 = 서버 공용 표", () => {
    expect(registry.docKinds.length).toBeGreaterThan(0);
    for (const d of registry.docKinds) {
      expect({ kind: d.kind, label: d.label }).toEqual({ kind: d.kind, label: LABELS[d.kind] });
    }
  });

  it("서버 표에 없는 종류를 웹이 따로 등록하지 않는다", () => {
    const unknown = registry.docKinds.map((d) => d.kind).filter((k) => !(k in LABELS));
    expect(unknown).toEqual([]);
  });
});
