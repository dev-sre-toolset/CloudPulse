import { useEffect } from 'react'
import { Outlet } from 'react-router-dom'
import Sidebar from './Sidebar'
import TopBar from './TopBar'
import TaskPanel from '../TaskPanel'
import useStore from '../../store'
import { accountsApi } from '../../services/api'

export default function Layout() {
  const { setAccounts, setActiveAccount, activeAccountId } = useStore()

  // Load the org's cloud accounts once so the global account selector is
  // populated on every page. If the selected account no longer exists, reset
  // to the aggregated view.
  useEffect(() => {
    accountsApi.list()
      .then((r) => {
        const accounts = r.data?.accounts || []
        setAccounts(accounts)
        if (activeAccountId !== 'all' && !accounts.some((a) => a.account_id === activeAccountId)) {
          setActiveAccount('all')
        }
      })
      .catch(() => { /* selector simply stays hidden if this fails */ })
  }, [])

  return (
    <div className="flex h-screen overflow-hidden bg-surface">
      <Sidebar />
      <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
        <TopBar />
        <main className="flex-1 overflow-y-auto p-6">
          <Outlet />
        </main>
      </div>
      <TaskPanel />
    </div>
  )
}
