import { EmployeeChatPage } from './pages/EmployeeChatPage'
import { RepDashboardPage } from './pages/RepDashboardPage'
import { isRepPath } from './viewModel'

function App() {
  return isRepPath(window.location.pathname) ? <RepDashboardPage /> : <EmployeeChatPage />
}

export default App
