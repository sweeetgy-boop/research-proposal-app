/** 서버에 닿지 못했을 때 브라우저가 주는 영어 문구를 우리말로 — 크롬·사파리·파이어폭스가 서로 다르다. */
const OFFLINE = /^(Failed to fetch|Load failed|NetworkError when attempting to fetch resource|The network connection was lost|The Internet connection appears to be offline)\b/i;

export const errorText = (error: Error): string => (OFFLINE.test(error.message) ? "서버에 연결할 수 없습니다." : error.message);
