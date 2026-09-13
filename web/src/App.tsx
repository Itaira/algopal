import { lazy, Suspense, type ReactNode } from "react";
import { useRoute, href } from "./lib/router";
import { Shell } from "./components/Shell";
import { Toasts } from "./components/toast";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Empty, Skeleton } from "./components/ui";
import { useStrategies } from "./lib/hooks";
import { AGENT_LABEL } from "./lib/format";
import { Overview } from "./pages/Overview";
import { Bots } from "./pages/Bots";

const BotPage = lazy(() => import("./pages/bot/BotPage"));
const Charts = lazy(() => import("./pages/Charts"));
const Activity = lazy(() => import("./pages/Activity"));
const Risk = lazy(() => import("./pages/Risk"));
const Research = lazy(() => import("./pages/Research"));
const RoadmapPage = lazy(() => import("./pages/Roadmap"));

function BotTitle({ id }: { id: string }) {
  const { data } = useStrategies();
  return <>{data?.find((s) => s.key === id)?.name ?? AGENT_LABEL[id] ?? id}</>;
}

export function App() {
  const r = useRoute();
  const [a, b] = r.path;
  let title = "Overview";
  let crumb: ReactNode = null;
  let page: ReactNode;
  switch (a) {
    case undefined:
      page = <Overview />;
      break;
    case "bots":
      if (b) {
        title = "Bots";
        crumb = <><a href={href("/bots")}>Bots</a><span>/</span><BotTitle id={b} /></>;
        page = <BotPage id={b} />;
      } else {
        title = "Bots";
        page = <Bots />;
      }
      break;
    case "charts":
      title = "Charts";
      page = <Charts />;
      break;
    case "activity":
      title = "Activity";
      page = <Activity />;
      break;
    case "risk":
      title = "Risk";
      page = <Risk />;
      break;
    case "research":
      title = "Research";
      page = <Research />;
      break;
    case "roadmap":
      title = "Roadmap";
      page = <RoadmapPage />;
      break;
    default:
      title = "Not found";
      page = <div className="page"><Empty title="This page does not exist" action={<a href={href("/")}>Go to the overview</a>}>The link may be from an older version of the dashboard.</Empty></div>;
  }
  return (
    <>
      <Shell title={title} crumb={crumb}>
        <ErrorBoundary key={r.path.join("/")}><Suspense fallback={<div className="page"><Skeleton rows={6} /></div>}>{page}</Suspense></ErrorBoundary>
      </Shell>
      <Toasts />
    </>
  );
}
