from django.contrib import admin
from django.http import JsonResponse
from django.urls import path

from accounts import views as acc
from agents import views as ai
from analytics import views as an
from audit import views as au
from conversations import views as cv
from directory import views as dr
from ops import views as opsv
from tickets import views as tk

api = [
    path("auth/login", acc.LoginView.as_view()),
    path("auth/logout", acc.LogoutView.as_view()),
    path("auth/me", acc.MeView.as_view()),
    path("auth/demo-accounts", acc.DemoAccountsView.as_view()),
    path("team", acc.TeamListView.as_view()),
    path("team/<uuid:pk>", acc.TeamMemberView.as_view()),
    # dashboard
    path("dashboard/overview", an.DashboardOverviewView.as_view()),
    path("dashboard/critical-tickets", an.CriticalTicketsView.as_view()),
    path("dashboard/activity", an.ActivityFeedView.as_view()),
    path("dashboard/queue-health", an.QueueHealthView.as_view()),
    path("dashboard/insights", an.DashboardInsightsView.as_view()),
    # tickets
    path("tickets", tk.TicketListCreateView.as_view()),
    path("tickets/export", opsv.TicketExportView.as_view()),
    path("tickets/changes", opsv.TicketChangesView.as_view()),
    path("tickets/archival", opsv.ArchivalView.as_view()),
    path("tickets/<str:pk>", tk.TicketDetailView.as_view()),
    path("tickets/<str:pk>/assign", tk.AssignView.as_view(mode="assign")),
    path("tickets/<str:pk>/reassign", tk.AssignView.as_view(mode="reassign")),
    path("tickets/<str:pk>/resolve", tk.ResolveView.as_view()),
    path("tickets/<str:pk>/close", tk.CloseView.as_view()),
    path("tickets/<str:pk>/unassign", opsv.UnassignView.as_view()),
    path("tickets/<str:pk>/csat", opsv.CSATView.as_view()),
    path("tickets/<str:pk>/handoff", opsv.TicketHandoffView.as_view()),
    path("tickets/<str:pk>/refund-case", opsv.RefundCaseView.as_view()),
    path("tickets/<str:pk>/suggested-answer", opsv.SuggestedAnswerView.as_view()),
    path("tickets/<str:pk>/related", tk.RelatedView.as_view()),
    path("tickets/<str:pk>/link", tk.LinkView.as_view()),
    path("tickets/<str:pk>/timeline", tk.TimelineView.as_view()),
    path("tickets/<str:pk>/notes", tk.NotesView.as_view()),
    path("tickets/<str:pk>/assignments", tk.AssignmentsView.as_view()),
    path("tickets/<str:pk>/intelligence", tk.TicketIntelligenceView.as_view()),
    path("tickets/<str:pk>/reclassify", tk.ReclassifyView.as_view()),
    path("tickets/<str:pk>/escalation-recommendation", tk.EscalationRecommendationView.as_view()),
    # agencies / suppliers / settings
    path("agencies", dr.AgencyListCreateView.as_view()),
    path("agencies/<uuid:pk>", dr.AgencyDetailView.as_view()),
    path("agencies/<uuid:pk>/tickets", dr.AgencyTicketsView.as_view()),
    path("agencies/<uuid:pk>/history", dr.AgencyHistoryView.as_view()),
    path("agencies/<uuid:pk>/intelligence", dr.AgencyIntelligenceView.as_view()),
    path("suppliers", dr.SupplierListView.as_view()),
    path("settings", dr.SettingsView.as_view()),
    # routing
    path("routing/recommend", tk.RoutingRecommendView.as_view()),
    path("routing/assign", tk.RoutingAssignView.as_view()),
    path("routing/agents", tk.RoutingAgentsView.as_view()),
    path("routing/history", tk.RoutingHistoryView.as_view()),
    # sla
    path("sla/overview", tk.SLAOverviewView.as_view()),
    path("sla/at-risk", tk.SLAListView.as_view(sla_state="AT_RISK")),
    path("sla/breached", tk.SLAListView.as_view(sla_state="BREACHED")),
    path("sla/ticket/<str:pk>", tk.SLATicketView.as_view()),
    path("sla/recalculate", tk.SLARecalculateView.as_view()),
    # conversations
    path("conversations", cv.ConversationListCreateView.as_view()),
    path("conversations/<uuid:pk>", cv.ConversationDetailView.as_view()),
    path("conversations/<uuid:pk>/messages", cv.MessagesView.as_view()),
    path("conversations/<uuid:pk>/inbound", cv.InboundView.as_view()),
    path("conversations/<uuid:pk>/recipients", cv.RecipientsView.as_view()),
    path("conversations/<uuid:pk>/recipients/<uuid:rid>", cv.RecipientDetailView.as_view()),
    # escalations
    path("escalations", tk.EscalationListCreateView.as_view()),
    path("escalations/<uuid:pk>", tk.EscalationDetailView.as_view()),
    path("escalations/<uuid:pk>/acknowledge", tk.EscalationAckView.as_view()),
    path("escalations/<uuid:pk>/resolve", tk.EscalationResolveView.as_view()),
    # insights
    path("insights/overview", an.InsightsOverviewView.as_view()),
    path("insights/themes", an.InsightsThemesView.as_view()),
    path("insights/suppliers", an.InsightsSuppliersView.as_view()),
    path("insights/agencies", an.InsightsAgenciesView.as_view()),
    path("insights/trends", an.InsightsTrendsView.as_view()),
    # ai
    path("ai/classify", ai.ClassifyView.as_view()),
    path("ai/context", ai.ContextView.as_view()),
    path("ai/draft-supplier-message", ai.DraftSupplierMessageView.as_view()),
    path("ai/analyze-ticket", ai.AnalyzeTicketView.as_view()),
    path("ai/generate-insights", ai.GenerateInsightsView.as_view()),
    path("ai/executions", ai.ExecutionsView.as_view()),
    path("insights/csat", opsv.CSATInsightsView.as_view()),
    # macros / canned replies
    path("macros", opsv.MacroListView.as_view()),
    path("macros/<uuid:pk>", opsv.MacroDetailView.as_view()),
    path("macros/<uuid:pk>/use", opsv.MacroUseView.as_view()),
    # webhooks
    path("webhooks", opsv.WebhookListView.as_view()),
    path("webhooks/echo", opsv.WebhookEchoView.as_view()),
    path("webhooks/<uuid:pk>", opsv.WebhookDetailView.as_view()),
    path("webhooks/<uuid:pk>/test", opsv.WebhookTestView.as_view()),
    path("webhooks/deliveries/<uuid:pk>/retry", opsv.WebhookRetryView.as_view()),
    # supplier / agency portal (token link, no login)
    path("portal/<str:token>", opsv.PortalView.as_view()),
    # audit
    path("audit-logs", au.AuditLogView.as_view()),
    path("audit-logs/actions", au.AuditActionsView.as_view()),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health", lambda r: JsonResponse({"status": "ok"})),
] + [path(f"api/v1/{p.pattern}", p.callback) for p in api]
