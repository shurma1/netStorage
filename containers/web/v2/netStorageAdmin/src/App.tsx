import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { adminRoutes, defaultAdminPath } from '@/app/admin-routes'
import { userDetailsRoute } from '@/app/user-paths'
import { AdminLayout } from '@/layouts/admin-layout'
import { UserDetailsPage } from '@/pages/user-details-page'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AdminLayout />}>
          <Route index element={<Navigate to={defaultAdminPath} replace />} />
          {adminRoutes.map(({ path, Page }) => (
            <Route key={path} path={path} element={<Page />} />
          ))}
          <Route path={userDetailsRoute} element={<UserDetailsPage />} />
          <Route path="*" element={<Navigate to={defaultAdminPath} replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
