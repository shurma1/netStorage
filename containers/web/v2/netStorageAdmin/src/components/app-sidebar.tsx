import { Link, matchPath, useLocation } from 'react-router'
import { adminRoutes } from '@/app/admin-routes'
import {
  Sidebar,
  SidebarContent,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from '@/components/ui/sidebar'
import { useSidebar } from '@/hooks/use-sidebar'

export function AppSidebar() {
  const { pathname } = useLocation()
  const { isMobile, setOpenMobile } = useSidebar()

  function closeMobileSidebar() {
    if (isMobile) setOpenMobile(false)
  }

  return (
    <Sidebar collapsible="icon">
      <SidebarContent className="px-2 py-3 max-md:pt-12">
        <nav aria-label="Разделы">
          <SidebarMenu>
            {adminRoutes.map(({ path, label, Icon }) => {
              const isActive = matchPath({ path, end: false }, pathname) !== null

              return (
                <SidebarMenuItem key={path}>
                  <SidebarMenuButton asChild isActive={isActive} tooltip={label}>
                    <Link
                      to={path}
                      aria-label={label}
                      aria-current={isActive ? 'page' : undefined}
                      onClick={closeMobileSidebar}
                    >
                      <Icon aria-hidden="true" />
                      <span className="group-data-[collapsible=icon]:hidden">{label}</span>
                    </Link>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              )
            })}
          </SidebarMenu>
        </nav>
      </SidebarContent>
    </Sidebar>
  )
}
