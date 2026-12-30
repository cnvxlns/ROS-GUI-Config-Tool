/** 라우팅과 레이아웃. */

import {
  Link,
  Outlet,
  RouterProvider,
  createRootRoute,
  createRoute,
  createRouter,
  useLocation,
} from '@tanstack/react-router'
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query'
import { useSafety, useStream, useWorkspace } from './api/client'
import { useChangeSet } from './api/changeset'
import { ChangeSetTray } from './components/ChangeSetTray'
import { Drivers, WorkspaceBadge } from './components/Drivers'
import { History } from './components/History'
import { NodeList } from './components/NodeList'
import { ParamEditor } from './components/ParamEditor'
import { Sidebar } from './components/Sidebar'

function Shell() {
  const queryClient = useQueryClient()
  const changeCount = useChangeSet((s) => s.changes.length)
  const setLiveStage = useChangeSet((s) => s.setLiveStage)
  const { data: safety } = useSafety()
  const { data: workspace } = useWorkspace()

  // 재연결 시 상태를 재동기화한다. 끊긴 동안의 이벤트는 재전송되지 않으므로
  // 캐시를 무효화해 다시 조회한다 (§7.3 WebSocket 규약).
  const { connected } = useStream((msg) => {
    if (msg.type === 'node_state') {
      queryClient.invalidateQueries({ queryKey: ['nodes'] })
    } else if (msg.type === 'changeset_progress') {
      setLiveStage(msg.stage)
    }
  })

  // 노드 상세(/nodes/...)도 "노드" 탭에 속한다.
  const inDrivers = useLocation({ select: (l) => l.pathname === '/drivers' })
  const inHistory = useLocation({ select: (l) => l.pathname.startsWith('/history') })

  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand__ros">ROS</span> Config
        </Link>
        <nav className="tabs">
          <Link to="/" className="tab" data-current={!inHistory && !inDrivers}>
            노드
          </Link>
          <Link to="/drivers" className="tab" data-current={inDrivers}>드라이버</Link>
          <Link to="/history" className="tab" data-current={inHistory}>
            이력
          </Link>
        </nav>
        <div className="topbar__status">
          <WorkspaceBadge />
          <span className="state">
            <span className={`mark mark--${connected ? 'on' : 'off'}`} />
            {connected ? '실시간 연결됨' : '연결 끊김'}
          </span>
          {safety && (
            <span
              className={safety.apply_allowed ? undefined : 'topbar__locked'}
              title={safety.reason}
            >
              안전 게이트 <span className="mono">{safety.mode}</span>
              {!safety.apply_allowed && ' · 적용 잠김'}
            </span>
          )}
          {changeCount > 0 && (
            // 변경 검토는 본문 맨 아래에 있다. 파라미터가 많으면 보이지 않으므로
            // 항상 떠 있는 헤더에서 바로 갈 수 있게 한다.
            <button
              type="button"
              className="button button--small button--solid"
              onClick={() =>
                document.getElementById('review')?.scrollIntoView({ block: 'end' })
              }
            >
              변경 {changeCount}건 검토
            </button>
          )}
        </div>
      </header>
      {workspace?.lock && <div className="panel panel--warn" role="status">{workspace.lock}</div>}

      <div className="layout">
        {!inHistory && !inDrivers && <Sidebar />}
        <main className={`content${inHistory || inDrivers ? ' content--wide' : ''}`}>
          <Outlet />
          <ChangeSetTray />
        </main>
      </div>
    </div>
  )
}

const rootRoute = createRootRoute({ component: Shell })

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: NodeList,
})

const nodeRoute = createRoute({
  getParentRoute: () => rootRoute,
  // 노드 이름은 선행 슬래시를 떼고 넘긴다. 아래에서 다시 붙인다.
  path: '/nodes/$node',
  component: NodeDetail,
})

function NodeDetail() {
  const { node } = nodeRoute.useParams()
  // key: 노드를 옮기면 검색어, 필터, 입력 중이던 글자를 버린다
  return <ParamEditor key={node} node={`/${node}`} />
}

const historyRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/history',
  component: History,
})

const driversRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/drivers',
  component: Drivers,
})

const routeTree = rootRoute.addChildren([indexRoute, nodeRoute, driversRoute, historyRoute])
const router = createRouter({ routeTree })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, refetchOnWindowFocus: false },
  },
})

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  )
}
