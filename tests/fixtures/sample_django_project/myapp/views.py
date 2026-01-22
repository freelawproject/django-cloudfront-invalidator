from django.http import HttpResponse
from django.shortcuts import render
from django.views.generic import DetailView, ListView

from .models import Article, User
from .utils import format_article_title, get_user_display_name


def home(request):
    """Home page view."""
    return render(request, "myapp/home.html")


def about(request):
    """About page view."""
    return render(request, "myapp/about.html")


class ArticleListView(ListView):
    """List all articles."""

    model = Article
    template_name = "myapp/article_list.html"
    context_object_name = "articles"


class ArticleDetailView(DetailView):
    """Show a single article."""

    model = Article
    template_name = "myapp/article_detail.html"
    context_object_name = "article"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["formatted_title"] = format_article_title(self.object)
        return context


def user_profile(request, pk):
    """User profile view."""
    user = User.objects.get(pk=pk)
    display_name = get_user_display_name(user)
    return render(
        request,
        "myapp/user_profile.html",
        {"user": user, "display_name": display_name},
    )


def api_articles(request):
    """API endpoint for articles."""
    return HttpResponse('{"articles": []}', content_type="application/json")


def api_article_detail(request, slug):
    """API endpoint for a single article."""
    return HttpResponse('{"article": {}}', content_type="application/json")
