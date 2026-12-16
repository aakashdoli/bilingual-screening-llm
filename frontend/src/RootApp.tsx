import { useEffect, useState } from "react";
import App from "./App";
import ReviewerApp from "./ReviewerApp";

function isReviewerRoute(): boolean {
  if (typeof window === "undefined") return false;
  return (
    window.location.pathname.startsWith("/reviewer") ||
    window.location.hash.startsWith("#/reviewer")
  );
}

export default function RootApp() {
  const [reviewerMode, setReviewerMode] = useState<boolean>(() => isReviewerRoute());

  useEffect(() => {
    const sync = () => setReviewerMode(isReviewerRoute());
    window.addEventListener("popstate", sync);
    window.addEventListener("hashchange", sync);
    return () => {
      window.removeEventListener("popstate", sync);
      window.removeEventListener("hashchange", sync);
    };
  }, []);

  return reviewerMode ? <ReviewerApp /> : <App />;
}
