from django.urls import path

from . import views

app_name = "myapp"

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("articles/", views.ArticleListView.as_view(), name="article-list"),
    path("articles/<slug:slug>/", views.ArticleDetailView.as_view(), name="article-detail"),
    path("users/<int:pk>/profile/", views.user_profile, name="user-profile"),
    path("api/articles/", views.api_articles, name="api-articles"),
    path("api/articles/<slug:slug>/", views.api_article_detail, name="api-article-detail"),
]
