// 글 그대로 보이면 안 되는 글자: 제어 문자(줄바꿈과 탭은 빼고), 방향을 바꾸거나 폭이 없는 글자, 줄과 문단의 구분자.
const HIDDEN = /(?![\n\t])[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu;

function spell(char: string): string {
  const code = (char.codePointAt(0) ?? 0).toString(16);
  return code.length > 4 ? `\\u{${code}}` : `\\u${code.padStart(4, "0")}`;
}

/** 보이지 않는 글자를 `\u202e`의 꼴로 푼다. */
export function reveal(text: string): string {
  return text.replace(HIDDEN, spell);
}

/**
 * 믿지 않는 글을 그리는 단 하나의 부품이다. 질문, 모델의 답, 도구의 입력과 결과, 대화의 이름, 거절 사유,
 * 기록에서 온 값은 모두 이것으로 그린다(contracts/console/README.md의 "글을 그리는 규칙").
 * 글로만 그리고, 글 안의 글자가 옆의 금액이나 부서의 차례를 바꾸지 못하게 가둔다(bdi).
 */
export function Untrusted({ text, block = false }: { text: string; block?: boolean }) {
  return (
    <bdi dir="ltr" className={block ? "untrusted block" : "untrusted"}>
      {reveal(text)}
    </bdi>
  );
}
