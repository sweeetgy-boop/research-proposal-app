/** 만든 파일 — 고치지 않는다. `npm run gen:final-report` (scripts/final_report_schema.py) · 명세 9b2dcd3365b7e7e9 */
export type paths = Record<string, never>;
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        Advisor: {
            /** @default  */
            name?: string;
            /** @default  */
            organization?: string;
        };
        Appendix: {
            blocks?: (components["schemas"]["Paragraph"] | components["schemas"]["TableBlock"] | components["schemas"]["FigureBlock"])[];
            id: string;
            /** @default  */
            title?: string;
        };
        CaptionLabel: {
            /** @enum {string} */
            kind: "table" | "figure";
            /** @default  */
            number?: string;
            /** @default  */
            title?: string;
        };
        Chapter: {
            id: string;
            sections?: components["schemas"]["Section"][];
            /**
             * @default planned
             * @enum {string}
             */
            status?: "planned" | "writing" | "written" | "failed";
            /** @default  */
            title?: string;
        };
        CheckNote: {
            reason: string;
            text: string;
        };
        FigureBlock: {
            /** @default 0 */
            height_mm?: number;
            id: string;
            /** @default  */
            image?: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "figure";
            notes?: string[];
            /**
             * @default source
             * @enum {string}
             */
            origin?: "ai" | "source" | "user";
            refs?: components["schemas"]["Ref"][];
            /** @default  */
            title?: string;
            /** @default 0 */
            width_mm?: number;
        };
        FinalReport: {
            appendices?: components["schemas"]["Appendix"][];
            chapters?: components["schemas"]["Chapter"][];
            /**
             * @default technology
             * @enum {string}
             */
            field?: "management" | "technology";
            front?: components["schemas"]["Front"];
            front_refs?: {
                [key: string]: components["schemas"]["Ref"][];
            };
            practical?: components["schemas"]["Paragraph"][];
            references?: components["schemas"]["Reference"][];
            /**
             * @default final
             * @enum {string}
             */
            report_kind?: "final" | "interim";
            summary?: components["schemas"]["ReportSummary"];
        };
        FinalReportFoundIn: {
            accept: string[];
            base_version: number;
        };
        FinalReportNewIn: {
            /**
             * @default technology
             * @enum {string}
             */
            field?: "management" | "technology";
            /**
             * @default final
             * @enum {string}
             */
            report_kind?: "final" | "interim";
            /** @default  */
            title?: string;
        };
        FinalReportNumberIn: {
            base_version: number;
            /** @default null */
            value?: string | null;
        };
        FinalReportOutlineIn: {
            base_version: number;
            plan: components["schemas"]["ReportPlan"];
        };
        FinalReportWriteIn: {
            /** @default null */
            chapters?: string[] | null;
        };
        FoundValue: {
            id: string;
            key: string;
            label: string;
            ref: components["schemas"]["Ref"];
            /** @default  */
            role?: string;
            value: string;
        };
        Front: {
            advisors?: components["schemas"]["Advisor"][];
            bibliographic?: {
                [key: string]: string;
            };
            /** @default  */
            classification_no?: string;
            /** @default  */
            department?: string;
            /** @default  */
            organization?: string;
            participation?: components["schemas"]["Participation"][];
            /** @default  */
            period?: string;
            /** @default  */
            printer?: string;
            /** @default  */
            publish_date?: string;
            /** @default  */
            publisher?: string;
            /** @default  */
            registration_no?: string;
            researchers?: components["schemas"]["Researcher"][];
            /** @default  */
            submit_date?: string;
            /** @default  */
            title?: string;
            /** @default  */
            title_en?: string;
            /** @default  */
            year?: string;
        };
        Missing: {
            /** @default null */
            block?: string | null;
            /** @enum {string} */
            kind: "table" | "figure" | "sentence" | "text" | "chapter";
            /** @default  */
            name?: string;
            reason: string;
            /** @default null */
            source?: string | null;
            /** @default  */
            where?: string;
        };
        NumberConflict: {
            /** @default null */
            chosen?: string | null;
            /** @default false */
            cleared?: boolean;
            /** @default false */
            hidden?: boolean;
            id: string;
            item: string;
            sides?: components["schemas"]["NumberSide"][];
            /** @default true */
            sure?: boolean;
            /** @default  */
            unit?: string;
        };
        NumberSide: {
            refs?: components["schemas"]["Ref"][];
            value: string;
        };
        Paragraph: {
            bold?: string[];
            checks?: components["schemas"]["CheckNote"][];
            id: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "paragraph";
            needs?: string[];
            /**
             * @default ai
             * @enum {string}
             */
            origin?: "ai" | "source" | "user";
            /** @default false */
            quote?: boolean;
            refs?: components["schemas"]["Ref"][];
            /** @default  */
            text?: string;
        };
        Participation: {
            /** @default  */
            name?: string;
            /** @default  */
            note?: string;
            /** @default  */
            part?: string;
        };
        PlanAppendix: {
            id: string;
            title: string;
            units?: string[];
        };
        PlanChapter: {
            id: string;
            /**
             * @default body
             * @enum {string}
             */
            role?: "intro" | "body" | "conclusion";
            sections?: components["schemas"]["PlanSection"][];
            title: string;
        };
        PlanSection: {
            id: string;
            /** @default 1 */
            level?: number;
            objects?: string[];
            title: string;
            units?: string[];
        };
        Ref: {
            block: string;
            /** @default null */
            heading?: string | null;
            /** @default null */
            page?: number | null;
            source: string;
        };
        Reference: {
            id: string;
            /**
             * @default ko
             * @enum {string}
             */
            lang?: "ko" | "en";
            /** @default null */
            source_id?: string | null;
            /** @default  */
            text?: string;
        };
        ReportCell: {
            /**
             * @default center
             * @enum {string}
             */
            align?: "left" | "center" | "right" | "justify";
            /** @default 1 */
            colspan?: number;
            /** @default false */
            header?: boolean;
            /** @default 1 */
            rowspan?: number;
            /** @default  */
            text?: string;
        };
        ReportJob: {
            /** @default 0 */
            calls?: number;
            chapters?: string[];
            /** @default  */
            current?: string;
            done?: string[];
            failed?: string[];
            id: string;
            /**
             * @default write
             * @enum {string}
             */
            kind?: "write" | "numbers";
            /** @default  */
            message?: string;
            skipped?: string[];
            /** @default  */
            started_at?: string;
            /**
             * @default queued
             * @enum {string}
             */
            status?: "queued" | "running" | "stopping" | "done" | "stopped" | "interrupted" | "failed";
            /** @default 0 */
            step?: number;
            /** @default 0 */
            steps?: number;
            /** @default  */
            updated_at?: string;
        };
        ReportPlan: {
            appendices?: components["schemas"]["PlanAppendix"][];
            /**
             * @default rule
             * @enum {string}
             */
            by?: "ai" | "rule" | "user";
            chapters?: components["schemas"]["PlanChapter"][];
            /** @default  */
            note?: string;
            practical?: string[];
        };
        ReportSummary: {
            content?: components["schemas"]["Paragraph"][];
            period?: components["schemas"]["Paragraph"][];
            purpose?: components["schemas"]["Paragraph"][];
            result?: components["schemas"]["Paragraph"][];
            title?: components["schemas"]["Paragraph"][];
        };
        Researcher: {
            /** @default  */
            affiliation?: string;
            /** @default  */
            name?: string;
            /** @default  */
            rank?: string;
            /** @default  */
            role?: string;
        };
        Section: {
            blocks?: (components["schemas"]["Paragraph"] | components["schemas"]["TableBlock"] | components["schemas"]["FigureBlock"])[];
            id: string;
            /** @default 1 */
            level?: number;
            /** @default  */
            title?: string;
        };
        SourceBlock: {
            basis?: ("style" | "outline" | "bookmark" | "toc" | "numbering" | "font" | "name")[];
            /** @default null */
            caption?: string | null;
            /** @default null */
            figure?: components["schemas"]["SourceFigure"] | null;
            id: string;
            /** @enum {string} */
            kind: "heading" | "paragraph" | "list_item" | "table" | "figure" | "caption";
            /** @default null */
            label?: components["schemas"]["CaptionLabel"] | null;
            /** @default null */
            level?: number | null;
            /** @default  */
            marker?: string;
            /** @default null */
            page?: number | null;
            /** @default null */
            page_end?: number | null;
            path?: string[];
            /** @default null */
            table?: components["schemas"]["SourceTable"] | null;
            targets?: string[];
            /** @default  */
            text?: string;
        };
        SourceEntry: {
            /** @default 0 */
            blocks?: number;
            /** @default 0 */
            figures?: number;
            /** @default  */
            format?: string;
            id: string;
            issues?: string[];
            name: string;
            /** @default null */
            pages?: number | null;
            /** @default  */
            sha?: string;
            /** @default 0 */
            size?: number;
            /** @default 0 */
            tables?: number;
            /** @default  */
            title?: string;
        };
        SourceFigure: {
            /** @default false */
            drawn?: boolean;
            /** @default 0 */
            height?: number;
            /** @default null */
            image?: string | null;
            /** @default  */
            media_type?: string;
            /** @default 0 */
            width?: number;
        };
        SourceTable: {
            cells?: components["schemas"]["TableCell"][];
            cols: number;
            rows: number;
        };
        SourceUnit: {
            blocks?: string[];
            /** @default 0 */
            chars?: number;
            id: string;
            /** @default 1 */
            level?: number;
            /** @default null */
            page?: number | null;
            path?: string[];
            /**
             * @default body
             * @enum {string}
             */
            role?: "body" | "reference" | "appendix" | "skip";
            source: string;
            title: string;
        };
        TableBlock: {
            id: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "table";
            notes?: string[];
            /**
             * @default source
             * @enum {string}
             */
            origin?: "ai" | "source" | "user";
            refs?: components["schemas"]["Ref"][];
            rows?: components["schemas"]["ReportCell"][][];
            /** @default  */
            title?: string;
        };
        TableCell: {
            col: number;
            /** @default 1 */
            col_span?: number;
            row: number;
            /** @default 1 */
            row_span?: number;
            /** @default  */
            text?: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
