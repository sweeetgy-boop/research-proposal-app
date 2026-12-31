/** 만든 파일 — 고치지 않는다. `npm run gen:periodicals` (scripts/periodical_schema.py) · 명세 0c71101a56e57400 */
export type paths = Record<string, never>;
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        AheadLine: {
            text?: components["schemas"]["Sentence"];
            /** @default  */
            when?: string;
        };
        AiProposal: {
            /**
             * @default true
             * @constant
             */
            ai_proposal?: true;
            /** @default false */
            checked?: boolean;
            /** @default  */
            heading?: string;
            id: string;
            sentences?: components["schemas"]["Sentence"][];
        };
        Bar: {
            /** @default  */
            about?: string;
            /** @default  */
            label?: string;
            measure?: components["schemas"]["Measure"];
            /** @default  */
            note?: string;
            /** @default false */
            strong?: boolean;
        };
        Bars: {
            bars?: components["schemas"]["Bar"][];
            /** @default  */
            caption?: string;
            /** @default  */
            condition?: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "bars";
            sources?: string[];
            /** @default  */
            title?: string;
        };
        BeforeAfter: {
            after?: components["schemas"]["Side"];
            before?: components["schemas"]["Side"];
            /** @default  */
            caption?: string;
            /** @default  */
            condition?: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "before_after";
            sources?: string[];
            /** @default  */
            title?: string;
        };
        BigFigure: {
            /** @default  */
            item?: string | "";
            measure?: components["schemas"]["Measure"];
            /** @default  */
            word?: string;
        };
        CompareFound: {
            kind: string;
            /** @default  */
            mine?: string;
            text: string;
            /** @default  */
            theirs?: string;
        };
        Compared: {
            /** @default false */
            confirmed?: boolean;
            found?: components["schemas"]["CompareFound"][];
            /** @default  */
            item?: string | "";
            key: string;
            /** @enum {string} */
            state: "same" | "different" | "unknown" | "unread";
        };
        Cover: {
            /** @default 0 */
            drawn?: number;
            /** @default  */
            image?: string;
            images?: components["schemas"]["CoverImage"][];
            /** @default 0 */
            lost_usd?: number;
            /** @default  */
            palette?: string;
            /** @default null */
            strip?: components["schemas"]["Strip"] | null;
            /** @default  */
            subtitle?: string;
            /** @default  */
            title?: string;
            /** @default  */
            topic?: string;
            topics?: components["schemas"]["CoverTopic"][];
        };
        CoverImage: {
            /** @default null */
            cost_usd?: number | null;
            /** @default  */
            created_at?: string;
            /** @default 0 */
            height?: number;
            notices?: string[];
            sha: string;
            /** @default  */
            topic?: string;
            /** @default 0 */
            width?: number;
        };
        CoverTopic: {
            id: string;
            items?: string[];
            /** @default  */
            palette?: string;
            /** @default  */
            reason?: string;
            scenes?: string[];
            /** @default  */
            subtitle?: string;
            title: string;
        };
        DayLine: {
            /** @default null */
            day?: string | null;
            /** @default false */
            happened?: boolean;
            /** @default false */
            strong?: boolean;
            text?: components["schemas"]["Sentence"];
        };
        DeepArticle: {
            /** @default  */
            about?: string;
            body?: components["schemas"]["Sentence"][];
            dark?: components["schemas"]["NoteBlock"];
            diagrams?: (components["schemas"]["BeforeAfter"] | components["schemas"]["Flow"] | components["schemas"]["Principle"] | components["schemas"]["Bars"])[];
            /** @default  */
            field?: string;
            notes?: components["schemas"]["NoteBlock"][];
            stages?: components["schemas"]["Stage"][];
            title?: components["schemas"]["Sentence"];
        };
        Fact: {
            conditions?: string[];
            measure: components["schemas"]["Measure"];
            text: string;
        };
        FieldPage: {
            ahead?: components["schemas"]["AheadLine"][];
            body?: components["schemas"]["Sentence"][];
            /** @default null */
            diagram?: (components["schemas"]["BeforeAfter"] | components["schemas"]["Flow"] | components["schemas"]["Principle"] | components["schemas"]["Bars"]) | null;
            elsewhere?: components["schemas"]["SeenElsewhere"][];
            field: string;
            figure?: components["schemas"]["BigFigure"];
            figure_note?: components["schemas"]["Sentence"][];
            /** @default null */
            infographic?: components["schemas"]["Infographic"] | null;
            /** @default  */
            label?: string;
            /** @default null */
            meaning?: components["schemas"]["AiProposal"] | null;
            others?: components["schemas"]["NewsRow"][];
            past?: components["schemas"]["PastNews"][];
            /** @default null */
            research?: components["schemas"]["Research"] | null;
            summary?: components["schemas"]["Sentence"];
            title?: components["schemas"]["Sentence"];
        };
        Fit: {
            /** @default false */
            clear?: boolean;
            /** @default  */
            con?: string;
            /** @default null */
            device?: components["schemas"]["KeyDevice"] | null;
            /** @default  */
            pro?: string;
            same: boolean;
            /** @default  */
            why?: string;
        };
        Flow: {
            /** @default  */
            caption?: string;
            /** @default  */
            condition?: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "flow";
            sources?: string[];
            steps?: components["schemas"]["FlowStep"][];
            /** @default  */
            title?: string;
        };
        FlowStep: {
            /** @default  */
            label?: string;
            measure?: components["schemas"]["Measure"];
            /** @default  */
            note?: string;
        };
        Highlight: {
            body?: components["schemas"]["Sentence"][];
            figure?: components["schemas"]["BigFigure"];
            id: string;
            title?: components["schemas"]["Sentence"];
        };
        Implication: {
            /**
             * @default true
             * @constant
             */
            ai_proposal?: true;
            /** @default false */
            checked?: boolean;
            facts?: components["schemas"]["ImpliedFact"][];
            id: string;
            /** @default  */
            reading?: string;
            /** @default  */
            title?: string;
        };
        Implications: {
            /** @default  */
            lead?: string;
            /** @default  */
            point?: string;
            rows?: components["schemas"]["Implication"][];
        };
        ImpliedFact: {
            /** @default  */
            label?: string;
            text?: components["schemas"]["Sentence"];
        };
        InfoBar: {
            /**
             * @default
             * @enum {string}
             */
            against?: "" | "base" | "more" | "less";
            figure?: components["schemas"]["BigFigure"];
            /** @default  */
            label?: string;
            /** @default false */
            strong?: boolean;
        };
        InfoCard: {
            bars?: components["schemas"]["InfoBar"][];
            body?: components["schemas"]["Sentence"][];
            figures?: components["schemas"]["InfoFigure"][];
            id: string;
            steps?: components["schemas"]["InfoStep"][];
            /** @default  */
            tag?: string;
            title?: components["schemas"]["Sentence"];
        };
        InfoFigure: {
            /** @default  */
            after?: string;
            figure?: components["schemas"]["BigFigure"];
            label?: components["schemas"]["Sentence"];
        };
        InfoSide: {
            /** @default true */
            better?: boolean;
            body?: components["schemas"]["Sentence"][];
            id: string;
            title?: components["schemas"]["Sentence"];
        };
        InfoStep: {
            /** @default  */
            label?: string;
            /** @default  */
            note?: string;
        };
        Infographic: {
            cards?: components["schemas"]["InfoCard"][];
            /** @default  */
            caution?: string;
            sides?: components["schemas"]["InfoSide"][];
            /** @default  */
            subtitle?: string;
            /** @default  */
            title?: string;
        };
        KeyDevice: {
            device: string;
            /** @default  */
            link?: string;
            /** @default  */
            quote?: string;
            /** @default  */
            title?: string;
        };
        LaneResult: {
            asked?: string[];
            capped?: string[];
            failed?: components["schemas"]["SourceFailure"][];
            /** @default 0 */
            found?: number;
            lane: string;
            /** @default 0 */
            merged?: number;
            /** @default 0 */
            no_date?: number;
            /** @default 0 */
            outside?: number;
            /** @default 0 */
            over?: number;
        };
        LeadArticle: {
            body?: components["schemas"]["Sentence"][];
            /** @default null */
            diagram?: (components["schemas"]["BeforeAfter"] | components["schemas"]["Flow"] | components["schemas"]["Principle"] | components["schemas"]["Bars"]) | null;
            /** @default  */
            field?: string;
            figure?: components["schemas"]["BigFigure"];
            figure_note?: components["schemas"]["Sentence"][];
            meaning?: components["schemas"]["AiProposal"];
            /** @default null */
            research?: components["schemas"]["Research"] | null;
            title?: components["schemas"]["Sentence"];
        };
        Measure: {
            /** @default  */
            unit?: string;
            /** @default  */
            value?: string;
        };
        MonthFlow: {
            lead?: components["schemas"]["Sentence"][];
            weeks?: components["schemas"]["WeekRow"][];
        };
        MonthPlan: {
            highlights?: components["schemas"]["Suggestion"][];
            picks?: string[];
            /** @default  */
            topic?: string;
            topics?: components["schemas"]["Suggestion"][];
        };
        MonthlyContent: {
            /** @default  */
            accent?: string;
            deep?: components["schemas"]["DeepArticle"];
            field_pages?: components["schemas"]["FieldPage"][];
            flow?: components["schemas"]["MonthFlow"];
            /** @default false */
            hand_edited?: boolean;
            highlights?: components["schemas"]["Highlight"][];
            /** @default null */
            implications?: components["schemas"]["Implications"] | null;
            insights?: components["schemas"]["Sentence"][];
            /** @default false */
            insights_checked?: boolean;
            /**
             * @default monthly
             * @constant
             */
            kind?: "monthly";
            news?: components["schemas"]["NewsRow"][];
            proposals?: components["schemas"]["ProjectProposal"][];
        };
        NewsItem: {
            ahead?: string[];
            also?: components["schemas"]["OtherPlace"][];
            done?: string[];
            facts?: components["schemas"]["Fact"][];
            /** @default  */
            field?: string;
            /** @default  */
            field_reason?: string;
            id: string;
            lane: string;
            /**
             * @default found
             * @enum {string}
             */
            origin?: "found" | "entered";
            /** @default  */
            outlet?: string;
            /** @default false */
            outside?: boolean;
            published: components["schemas"]["SourceDate"];
            related?: string[];
            /** @default false */
            retitled?: boolean;
            /** @default  */
            short_title?: string;
            /** @default  */
            source?: string | "";
            /** @default null */
            study?: components["schemas"]["Study"] | null;
            /** @default  */
            summary?: string;
            tags?: string[];
            terms?: string[];
            title: string;
            /** @default  */
            title_before?: string;
            /** @default  */
            url?: string;
            /** @default 0 */
            weight?: number;
            /** @default  */
            why?: string;
        };
        NewsRow: {
            body?: components["schemas"]["Sentence"][];
            /** @default  */
            field?: string;
            id: string;
            /** @default  */
            lane?: string;
            title?: components["schemas"]["Sentence"];
        };
        NoteBlock: {
            body?: components["schemas"]["Sentence"][];
            id: string;
            /** @default false */
            limit?: boolean;
            title?: components["schemas"]["Sentence"];
        };
        OtherPlace: {
            /** @default  */
            outlet?: string;
            /** @default  */
            url?: string;
        };
        Palette: {
            accent: string;
            accent_text: string;
            body: string;
            box: string;
            /** @default  */
            calm?: string | "";
            dark: string;
            dark_accent: string;
            id: string;
            ink: string;
            label: string;
            line: string;
            muted: string;
            on_dark: string;
            paper: string;
            second: string;
            second_text: string;
            soft: string;
        };
        PastNews: {
            issue: string;
            /** @default  */
            issue_label?: string;
            /** @default  */
            outlet?: string;
            /** @default null */
            published?: string | null;
            /** @default  */
            title?: string;
            /** @default  */
            url?: string;
        };
        PeriodicalCoverIn: {
            base_version: number;
            /** @default null */
            image?: string | null;
            /** @default null */
            palette?: string | null;
            /** @default null */
            strip?: components["schemas"]["Strip"] | null;
            /** @default null */
            subtitle?: string | null;
            /** @default null */
            title?: string | null;
            /** @default null */
            topic?: string | null;
        };
        PeriodicalEntryIn: {
            base_version: number;
            /** @default  */
            field?: string;
            lane: string;
            outlet: string;
            published: string;
            /** @default false */
            replace?: boolean;
            /** @default  */
            text?: string;
            title: string;
            url: string;
            /** @default  */
            why?: string;
        };
        PeriodicalJob: {
            /** @default 0 */
            cost_usd?: number;
            /** @default 0 */
            done?: number;
            id: string;
            /** @enum {string} */
            kind: "find" | "plan" | "write" | "topics" | "paint" | "compare" | "studies" | "study_text" | "implied";
            /** @default  */
            message?: string;
            notices?: string[];
            /** @default  */
            started_at?: string;
            /**
             * @default running
             * @enum {string}
             */
            status?: "running" | "stopping" | "done" | "failed" | "stopped" | "interrupted";
            /** @default 0 */
            total?: number;
            /** @default  */
            updated_at?: string;
        };
        Principle: {
            /** @default  */
            caption?: string;
            /** @default  */
            condition?: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "principle";
            rows?: components["schemas"]["PrincipleRow"][];
            sources?: string[];
            /** @default  */
            title?: string;
        };
        PrincipleRow: {
            /**
             * @default none
             * @enum {string}
             */
            arrows?: "none" | "in" | "out" | "left" | "right";
            /** @default  */
            name?: string;
            /** @default  */
            note?: string;
            /**
             * @default straight
             * @enum {string}
             */
            shape?: "straight" | "bent" | "gap";
            /** @default  */
            state?: string;
            /**
             * @default neutral
             * @enum {string}
             */
            tone?: "neutral" | "warm" | "cool";
        };
        Problem: {
            code: string;
            /** @default  */
            key?: string;
            /** @default  */
            label?: string;
            names?: components["schemas"]["SeenName"][];
            /** @default  */
            quote?: string;
            /** @default  */
            slot?: string;
            text: string;
        };
        ProjectProposal: {
            /**
             * @default true
             * @constant
             */
            ai_proposal?: true;
            basis?: components["schemas"]["Sentence"][];
            /** @default false */
            checked?: boolean;
            id: string;
            /** @default  */
            title?: string;
            /** @default  */
            use?: string;
            /** @default  */
            work?: string;
        };
        Research: {
            entries?: components["schemas"]["StudyEntry"][];
            /** @default  */
            topic?: string;
        };
        SeenElsewhere: {
            text?: components["schemas"]["Sentence"];
            /**
             * @default lead
             * @enum {string}
             */
            where?: "lead" | "deep";
        };
        SeenName: {
            key: string;
            near: string;
            word: string;
        };
        Sentence: {
            bold?: string[];
            /**
             * @default ai
             * @enum {string}
             */
            by?: "ai" | "person";
            sources?: string[];
            /** @default  */
            text?: string;
        };
        Side: {
            /** @default  */
            about?: string;
            /** @default  */
            label?: string;
            lines?: string[];
            measure?: components["schemas"]["Measure"];
        };
        SourceDate: {
            /** @default null */
            precision?: ("day" | "month" | "year") | null;
            /** @default  */
            raw?: string;
            /** @default null */
            value?: string | null;
        };
        SourceFailure: {
            /** @enum {string} */
            reason: "connection" | "timeout" | "refused" | "quota" | "no_key" | "bad_answer";
            source: string;
        };
        Stage: {
            cases?: components["schemas"]["StageCase"][];
            id: string;
            /** @default  */
            name?: string;
            /** @default  */
            note?: string;
        };
        StageCase: {
            /** @default  */
            name?: string;
            text?: components["schemas"]["Sentence"];
        };
        Strip: {
            /** @default 0.5 */
            x?: number;
            /** @default 0.5 */
            y?: number;
        };
        Study: {
            /** @default null */
            announced?: string | null;
            /** @default null */
            ended?: string | null;
            /** @default null */
            fit?: components["schemas"]["Fit"] | null;
            /** @default  */
            issue?: string;
            /** @enum {string} */
            kind: "paper" | "project" | "patent";
            /**
             * @default
             * @enum {string}
             */
            method?: "" | "수식 계산" | "최적화 계산" | "모의실험" | "실험실 시험" | "현장 시험";
            /** @default  */
            method_basis?: string;
            number: string;
            /** @default null */
            opened?: string | null;
            /** @default  */
            org?: string;
            /** @default null */
            registered?: string | null;
            /** @default false */
            results?: boolean;
            /** @enum {string} */
            side: "world" | "home";
            /** @default null */
            started?: string | null;
            /**
             * @default
             * @enum {string}
             */
            status?: "" | "opened" | "registered";
        };
        StudyEntry: {
            body?: components["schemas"]["Sentence"][];
            id: string;
            item: string;
            title?: components["schemas"]["Sentence"];
        };
        Suggestion: {
            id: string;
            items?: string[];
            /** @default  */
            reason?: string;
            title: string;
        };
        WeekRow: {
            /** Format: date */
            end: string;
            /** @default  */
            issue?: string;
            lines?: components["schemas"]["DayLine"][];
            /** Format: date */
            start: string;
        };
        WeeklyContent: {
            /** @default  */
            accent?: string;
            field_pages?: components["schemas"]["FieldPage"][];
            /** @default false */
            hand_edited?: boolean;
            highlights?: components["schemas"]["Highlight"][];
            /**
             * @default weekly
             * @constant
             */
            kind?: "weekly";
            lead?: components["schemas"]["LeadArticle"];
            news?: components["schemas"]["NewsRow"][];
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
