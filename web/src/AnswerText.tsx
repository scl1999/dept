import Markdown from "react-markdown";

function citationHref(value: string) {
  try {
    const { protocol, username, password } = new URL(value);
    if (
      (protocol === "https:" || protocol === "http:") &&
      !username &&
      !password
    ) {
      return value;
    }
  } catch {
    return undefined;
  }
  return undefined;
}

export function AnswerText({ text }: { text: string }) {
  return (
    <div className="answer-body">
      <Markdown
        skipHtml
        disallowedElements={["img"]}
        urlTransform={citationHref}
        components={{
          a: ({ href, children }) =>
            href ? (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            ) : (
              <>{children}</>
            ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}
