using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Text.Json;
using System.Threading.Tasks;
using Forms = System.Windows.Forms;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Windows.Media.Core;

namespace AgentDuetTeam;

public sealed partial class MainWindow : Window
{
    public sealed record LineItem(string? Id, string Display, string Detail);
    public sealed record PersonItem(string Id, string Display, string Detail)
    {
        public string Initials => string.Join("", Display.Split(' ', StringSplitOptions.RemoveEmptyEntries)
            .Take(2).Select(part => part[0])).ToUpperInvariant();
    }
    public sealed record CallItem(string Id, string Title, string Detail, string Audio);

    private readonly HttpClient probe = new() { Timeout = TimeSpan.FromSeconds(2) };
    private readonly string home = Environment.GetEnvironmentVariable("AGENTDUET_HOME") is { Length: > 0 } value
        ? value : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".agentduet-team");
    private readonly Forms.NotifyIcon tray;
    private readonly DispatcherTimer timer = new() { Interval = TimeSpan.FromSeconds(5) };
    private Uri? site;
    private DaemonApi? api;
    private Process? daemon;
    private bool quitting, loadingSettings, updatingLists, refreshing, setupMode, narrowListOnly;
    private bool signedIn, byKey;
    private string? pickedLine, pickedPerson;
    private List<PersonItem> allPeople = [];
    private readonly Dictionary<string, CallItem> calls = [];

    public MainWindow()
    {
        InitializeComponent();
        RootGrid.RequestedTheme = ElementTheme.Dark;
        ExtendsContentIntoTitleBar = true;
        SetTitleBar(TitleDragRegion);
        AppWindow.Resize(new Windows.Graphics.SizeInt32(768, 525));
        AppWindow.Closing += (_, args) =>
        {
            if (!quitting) { args.Cancel = true; AppWindow.Hide(); }
        };
        tray = new Forms.NotifyIcon
        {
            Text = "AgentDuet Team — recording in the background",
            Icon = MakeIcon(), Visible = true, ContextMenuStrip = new Forms.ContextMenuStrip()
        };
        tray.ContextMenuStrip.Items.Add("Open AgentDuet Team", null, (_, _) => ShowWindow());
        tray.ContextMenuStrip.Items.Add("Quit AgentDuet Team", null, async (_, _) => await QuitAsync());
        tray.DoubleClick += (_, _) => ShowWindow();
        timer.Tick += async (_, _) =>
        {
            await RefreshAsync();
            if (SettingsPanel.Visibility == Visibility.Visible) await LoadSettingsAsync(false);
        };
        _ = StartAsync();
    }

    private static Icon MakeIcon()
    {
        using var bitmap = new Bitmap(32, 32);
        using var graphics = Graphics.FromImage(bitmap);
        graphics.Clear(Color.FromArgb(101, 85, 233));
        using var font = new Font("Segoe UI", 20, FontStyle.Bold, GraphicsUnit.Pixel);
        using var brush = new SolidBrush(Color.White);
        graphics.DrawString("T", font, brush, 8, 3);
        return Icon.FromHandle(bitmap.GetHicon());
    }

    private void ShowWindow() => DispatcherQueue.TryEnqueue(() => { AppWindow.Show(); Activate(); });
    private async void Retry_Click(object sender, RoutedEventArgs e) => await StartAsync();
    private async void Refresh_Click(object sender, RoutedEventArgs e) => await RefreshAsync();

    private async Task StartAsync()
    {
        LoadingPanel.Visibility = Visibility.Visible;
        StatusText.Text = "Starting AgentDuet Team…";
        Progress.IsActive = true;
        RetryButton.Visibility = Visibility.Collapsed;
        try
        {
            site = await FindLiveSiteAsync();
            if (site is null)
            {
                var executable = Path.Combine(AppContext.BaseDirectory, "daemon", "agentduet-team-daemon.exe");
                if (!File.Exists(executable)) throw new FileNotFoundException("The Team recording service is missing.", executable);
                Directory.CreateDirectory(Path.Combine(home, "run"));
                daemon = Process.Start(new ProcessStartInfo(executable, "run --headless")
                {
                    UseShellExecute = false, CreateNoWindow = true,
                    WorkingDirectory = Path.GetDirectoryName(executable)!
                });
                for (var i = 0; i < 180 && site is null && daemon?.HasExited != true; i++)
                {
                    await Task.Delay(250);
                    site = await FindLiveSiteAsync();
                }
                if (site is null)
                    throw new InvalidOperationException("The recording service did not answer. See " +
                        Path.Combine(home, "run", "daemon.log") + ".");
            }
            api = new DaemonApi(site);
            LoadingPanel.Visibility = Visibility.Collapsed;
            HubPanel.Visibility = Visibility.Visible;
            ApplyResponsive();
            await RefreshAsync();
            var setup = await api.Get("/api/setup/current");
            var terms = await api.Get("/api/terms");
            if (!terms.Bool("agreed")) await ShowTermsAsync(terms);
            if (setup.Bool("needs_setup"))
            {
                setupMode = true;
                FinishButton.Visibility = Visibility.Visible;
                await ShowSettingsAsync();
                if (!signedIn && !byKey) await ShowSignInDialogAsync();
            }
            timer.Start();
        }
        catch (Exception error)
        {
            StatusText.Text = error.Message;
            Progress.IsActive = false;
            RetryButton.Visibility = Visibility.Visible;
        }
    }

    private async Task<Uri?> FindLiveSiteAsync()
    {
        try
        {
            var text = (await File.ReadAllTextAsync(Path.Combine(home, "run", "site-url"))).Trim();
            if (!Uri.TryCreate(text, UriKind.Absolute, out var candidate) ||
                candidate.Scheme != "http" || candidate.Host != "127.0.0.1" ||
                candidate.Port <= 0 || !candidate.Query.Contains("t=")) return null;
            using var response = await probe.GetAsync(new Uri(candidate, "/api/state" + candidate.Query));
            return response.IsSuccessStatusCode ? candidate : null;
        }
        catch (Exception) { return null; }
    }

    private async Task RefreshAsync()
    {
        if (api is null || refreshing) return;
        refreshing = true;
        try
        {
            var query = "/api/threads?open=" + Uri.EscapeDataString(pickedPerson ?? "");
            if (pickedLine is not null) query += "&line=" + Uri.EscapeDataString(pickedLine);
            var panelTask = api.Get("/api/panel");
            var threadsTask = api.Get(query);
            await Task.WhenAll(panelTask, threadsTask);
            var panel = panelTask.Result;
            var threads = threadsTask.Result;
            if (panel.At("ok").ValueKind == JsonValueKind.False ||
                threads.At("ok").ValueKind == JsonValueKind.False)
                throw new InvalidOperationException(panel.Str("message").Length > 0 ? panel.Str("message") : threads.Str("message"));
            var channel = panel.Str("channel");
            ConnectionText.Text = channel switch
            {
                "live" => "Connected",
                "unset" => "Not signed in",
                "connecting" or "retrying" => "Connecting…",
                _ => "Not connected"
            };
            ConnectionDot.Fill = new SolidColorBrush(channel == "live"
                ? Windows.UI.Color.FromArgb(255, 107, 208, 113)
                : Windows.UI.Color.FromArgb(255, 170, 170, 170));
            var lineRows = new List<LineItem> { new(null, "All company lines", "Every employee") };
            foreach (var line in threads.Array("lines"))
            {
                var id = line.Str("line");
                lineRows.Add(new(id, line.Str("display").Length > 0 ? line.Str("display") :
                    id.Length > 0 ? id : "Unknown line", $"{line.Number("calls")} calls · {line.Number("people")} callers"));
            }
            if (pickedLine is not null && !lineRows.Any(l => l.Id == pickedLine)) pickedLine = null;
            allPeople = threads.Array("people").Select(p => new PersonItem(
                p.Str("who"), p.Str("display").Length > 0 ? p.Str("display") : p.Str("who"),
                $"{(p.At("call_count").ValueKind == JsonValueKind.Number ? p.Number("call_count") : p.Array("calls").Count())} calls" +
                (p.Number("unread") > 0 ? $" · {p.Number("unread")} new" : ""))).ToList();
            if (pickedPerson is null && allPeople.Count > 0)
            {
                pickedPerson = allPeople[0].Id;
                var fullQuery = "/api/threads?open=" + Uri.EscapeDataString(pickedPerson);
                if (pickedLine is not null) fullQuery += "&line=" + Uri.EscapeDataString(pickedLine);
                threads = await api.Get(fullQuery);
            }
            updatingLists = true;
            LinesList.ItemsSource = lineRows;
            LinesList.SelectedItem = lineRows.FirstOrDefault(l => l.Id == pickedLine) ?? lineRows[0];
            ShowPeople();
            updatingLists = false;
            var selected = threads.Array("people").FirstOrDefault(p => p.Str("who") == pickedPerson);
            calls.Clear();
            if (selected.ValueKind == JsonValueKind.Object)
            {
                PersonTitle.Text = selected.Str("display").Length > 0 ? selected.Str("display") : selected.Str("who");
                RenameBox.Text = selected.Str("display") == selected.Str("who") ? "" : selected.Str("display");
                PersonInitials.Text = new PersonItem(selected.Str("who"), PersonTitle.Text, "").Initials;
                AddContactButton.Visibility = Visibility.Visible;
                var rows = new List<CallItem>();
                foreach (var call in selected.Array("calls").Reverse())
                {
                    var id = call.Str("call_id");
                    var state = call.Bool("missed") ? "Missed call" : call.Bool("norecording") ? "No recording" :
                        call.Bool("silent") ? "No audio" : "Recording ready";
                    var detail = call.Str("started");
                    if (detail.Length == 0) detail = call.Str("at");
                    var title = DateTime.TryParse(detail, out var when)
                        ? (when.Date == DateTime.Today ? "Today at " + when.ToString("h:mm tt") : when.ToString("d MMM, h:mm tt"))
                        : detail.Replace('T', ' ');
                    var seconds = call.At("seconds").ValueKind == JsonValueKind.Number
                        ? call.At("seconds").GetDouble() : 0;
                    var meta = (call.Bool("outgoing") ? "Outgoing" : "Incoming") + " · Voice call" +
                        (seconds > 0 ? " · " + TimeSpan.FromSeconds(seconds).ToString(@"m\:ss") : "");
                    if (state != "Recording ready") meta = state + " · " + meta;
                    if (call.Str("line").Length > 0) meta += " · line " + call.Str("line");
                    var item = new CallItem(id, title, meta,
                        call.Str("audio"));
                    rows.Add(item);
                    calls[id] = item;
                }
                CallsList.ItemsSource = rows;
                if (selected.Number("unread") > 0)
                {
                    var newest = selected.Array("calls").Select(c => c.Str("at")).DefaultIfEmpty("").Max() ?? "";
                    _ = api.Post("/api/seen", new { who = pickedPerson, at = newest });
                }
            }
            else
            {
                PersonTitle.Text = "Select a caller";
                PersonInitials.Text = "";
                PersonSubtitle.Text = "";
                AddContactButton.Visibility = Visibility.Collapsed;
                CallsList.ItemsSource = Array.Empty<CallItem>();
            }
            if (selected.ValueKind == JsonValueKind.Object)
                PersonSubtitle.Text = selected.Str("who") + " · " + calls.Count +
                    (calls.Count == 1 ? " call" : " calls");
            ApplyResponsive();
        }
        catch (Exception error) { ConnectionText.Text = "Service unavailable: " + error.Message; }
        finally { refreshing = false; updatingLists = false; }
    }

    private void ShowPeople()
    {
        var term = SearchBox.Text.Trim();
        var digits = new string(term.Where(char.IsDigit).ToArray());
        var shown = allPeople.Where(p => term.Length == 0 ||
            p.Display.Contains(term, StringComparison.OrdinalIgnoreCase) ||
            p.Id.Contains(term, StringComparison.OrdinalIgnoreCase) ||
            (digits.Length >= 3 && new string(p.Id.Where(char.IsDigit).ToArray()).Contains(digits))).ToList();
        PeopleList.ItemsSource = shown;
        PeopleList.SelectedItem = shown.FirstOrDefault(p => p.Id == pickedPerson);
    }

    private async void Lines_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (updatingLists || LinesList.SelectedItem is not LineItem line) return;
        pickedLine = line.Id;
        pickedPerson = null;
        await RefreshAsync();
    }
    private async void People_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (updatingLists || PeopleList.SelectedItem is not PersonItem person) return;
        pickedPerson = person.Id;
        narrowListOnly = false;
        await RefreshAsync();
    }
    private void Search_TextChanged(object sender, TextChangedEventArgs e)
    {
        if (updatingLists) return;
        updatingLists = true;
        ShowPeople();
        updatingLists = false;
    }

    private async void PlayCall_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: string id } || !calls.TryGetValue(id, out var call)) return;
        if (call.Audio.Length == 0 || !File.Exists(call.Audio)) { await MessageAsync("This call has no playable merged recording yet."); return; }
        Player.Source = MediaSource.CreateFromUri(new Uri(Path.GetFullPath(call.Audio)));
        PlayerShell.Visibility = Visibility.Visible;
        Player.MediaPlayer.Play();
    }
    private async void DeleteCall_Click(object sender, RoutedEventArgs e)
    {
        if (api is null || sender is not Button { Tag: string id }) return;
        var answer = await Dialog("Delete this call and its recording?", "This removes the call and its files.", "Delete", "Cancel");
        if (!answer) return;
        Player.MediaPlayer?.Pause();
        var reply = await api.Post("/api/calls/delete", new { call = id });
        if (!reply.Bool("ok")) await MessageAsync(reply.Str("message"));
        await RefreshAsync();
    }
    private async void ExportCall_Click(object sender, RoutedEventArgs e)
    {
        if (sender is Button { Tag: string id }) await ExportLogsAsync(id);
    }
    private async void ExportLogs_Click(object sender, RoutedEventArgs e) => await ExportLogsAsync(null);
    private async Task ExportLogsAsync(string? call)
    {
        if (api is null) return;
        using var dialog = new Forms.SaveFileDialog
        {
            Filter = "Zip archive|*.zip", DefaultExt = "zip", AddExtension = true,
            FileName = "AgentDuet Team Logs " + DateTime.Now.ToString("yyyy-MM-dd") + ".zip"
        };
        if (dialog.ShowDialog() != Forms.DialogResult.OK) return;
        try
        {
            var path = "/api/logs" + (call is null ? "" : "?call=" + Uri.EscapeDataString(call));
            await File.WriteAllBytesAsync(dialog.FileName, await api.Download(path));
            await MessageAsync("Logs saved. They include caller names and numbers; a call export also includes its recording.");
        }
        catch (Exception error) { await MessageAsync("Could not export logs: " + error.Message); }
    }
    private async void SaveName_Click(object sender, RoutedEventArgs e)
    {
        if (api is null || pickedPerson is null) return;
        await api.Post("/api/name", new { who = pickedPerson, name = RenameBox.Text });
        await RefreshAsync();
    }
    private async void EditName_Click(object sender, RoutedEventArgs e)
    {
        if (api is null || pickedPerson is null) return;
        var input = new TextBox { Text = RenameBox.Text, PlaceholderText = "Caller name" };
        var dialog = new ContentDialog
        {
            XamlRoot = Content.XamlRoot, Title = "Edit caller name", Content = input,
            PrimaryButtonText = "Save", CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary
        };
        if (await dialog.ShowAsync() != ContentDialogResult.Primary) return;
        var reply = await api.Post("/api/name", new { who = pickedPerson, name = input.Text.Trim() });
        if (!reply.Bool("ok")) await MessageAsync(reply.Str("message"));
        await RefreshAsync();
    }
    private async void AddContact_Click(object sender, RoutedEventArgs e)
    {
        if (api is null || pickedPerson is null) return;
        var reply = await api.Post("/api/contacts/add", new { who = pickedPerson });
        if (!reply.Bool("ok")) await MessageAsync(reply.Str("message"));
    }
    private async void OpenFolder_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        var reply = await api.Post("/api/reveal", new { folder = "recordings" });
        if (!reply.Bool("ok")) await MessageAsync(reply.Str("message"));
    }

    private async void Settings_Click(object sender, RoutedEventArgs e) => await ShowSettingsAsync();
    private async Task ShowSettingsAsync()
    {
        HubPanel.Visibility = Visibility.Collapsed;
        SettingsPanel.Visibility = Visibility.Visible;
        HeaderBackButton.Visibility = Visibility.Visible;
        HeaderSettingsButton.Visibility = Visibility.Collapsed;
        SelectSettingsSection("account");
        await LoadSettingsAsync(true);
    }
    private void Back_Click(object sender, RoutedEventArgs e)
    {
        if (SettingsPanel.Visibility == Visibility.Visible)
        {
            SettingsPanel.Visibility = Visibility.Collapsed;
            HubPanel.Visibility = Visibility.Visible;
            HeaderBackButton.Visibility = Visibility.Collapsed;
            HeaderSettingsButton.Visibility = Visibility.Visible;
        }
        else narrowListOnly = true;
        ApplyResponsive();
    }
    private void BackToPeople_Click(object sender, RoutedEventArgs e)
    {
        narrowListOnly = true;
        ApplyResponsive();
    }
    private void Root_SizeChanged(object sender, SizeChangedEventArgs e) => ApplyResponsive();
    private void ApplyResponsive()
    {
        if (HubPanel is null || PeopleColumn is null || DetailColumn is null) return;
        var narrow = RootGrid.ActualWidth < 650;
        if (narrow)
        {
            var list = narrowListOnly || pickedPerson is null;
            PeopleColumn.Width = list ? new GridLength(1, GridUnitType.Star) : new GridLength(0);
            DetailColumn.Width = list ? new GridLength(0) : new GridLength(1, GridUnitType.Star);
            PeoplePanel.Visibility = list ? Visibility.Visible : Visibility.Collapsed;
            HubDetail.Visibility = list ? Visibility.Collapsed : Visibility.Visible;
            BackToPeopleButton.Visibility = list ? Visibility.Collapsed : Visibility.Visible;
        }
        else
        {
            PeopleColumn.Width = new GridLength(238);
            DetailColumn.Width = new GridLength(1, GridUnitType.Star);
            PeoplePanel.Visibility = HubDetail.Visibility = Visibility.Visible;
            BackToPeopleButton.Visibility = Visibility.Collapsed;
        }
    }
    private void AccountNav_Click(object sender, RoutedEventArgs e) => SelectSettingsSection("account");
    private void RecordingNav_Click(object sender, RoutedEventArgs e) => SelectSettingsSection("recording");
    private void PermissionsNav_Click(object sender, RoutedEventArgs e) => SelectSettingsSection("permissions");
    private void AboutNav_Click(object sender, RoutedEventArgs e) => SelectSettingsSection("about");
    private void SelectSettingsSection(string section)
    {
        foreach (var (name, nav, pane) in new[]
        {
            ("account", AccountNav, AccountSection),
            ("recording", RecordingNav, RecordingSection),
            ("permissions", PermissionsNav, PermissionsSection),
            ("about", AboutNav, AboutSection)
        })
        {
            var selected = name == section;
            pane.Visibility = selected ? Visibility.Visible : Visibility.Collapsed;
            nav.Background = new SolidColorBrush(selected
                ? Windows.UI.Color.FromArgb(255, 43, 43, 43)
                : Windows.UI.Color.FromArgb(0, 0, 0, 0));
            nav.BorderBrush = new SolidColorBrush(selected
                ? Windows.UI.Color.FromArgb(255, 245, 245, 245)
                : Windows.UI.Color.FromArgb(0, 0, 0, 0));
            nav.BorderThickness = new Thickness(selected ? 1 : 0);
        }
    }
    private async Task LoadSettingsAsync(bool initial)
    {
        if (api is null) return;
        try
        {
            var current = await api.Get("/api/setup/current");
            var panel = await api.Get("/api/panel");
            if (current.At("ok").ValueKind == JsonValueKind.False) throw new InvalidOperationException(current.Str("message"));
            loadingSettings = true;
            if (initial)
            {
                NameBox.Text = current.Str("name");
                PhoneBox.Text = current.Str("phone");
                UuidBox.Text = current.Str("offer_uuid");
            }
            var oauth = current.At("oauth");
            signedIn = oauth.Bool("signed_in");
            byKey = current.Str("key_hint").Length > 0;
            AccountNameText.Text = current.Str("name").Length > 0 ? current.Str("name") : "Not set";
            AccountPhoneText.Text = current.Str("phone").Length > 0 ? current.Str("phone") : "Not set";
            AccountStatus.Text = signedIn || byKey ? "● Connected" : "● Not signed in";
            AccountIdentityText.Text = signedIn ? oauth.Str("email") : byKey ? "Key " + current.Str("key_hint") : "No account connected";
            AccountActionButton.Content = signedIn ? "Sign out…" : byKey ? "Change…" : "Sign in…";
            StorageText.Text = panel.Str("storage");
            RecordSwitch.IsOn = current.Bool("record_calls");
            LoginSwitch.IsOn = current.Bool("start_at_login");
            FinishButton.Visibility = setupMode ? Visibility.Visible : Visibility.Collapsed;
            var about = await api.Get("/api/about");
            AboutText.Text = about.Str("version");
        }
        catch (Exception error) { SettingsNotice.Text = error.Message; }
        finally { loadingSettings = false; }
    }
    private async void EditAccount_Click(object sender, RoutedEventArgs e)
    {
        if (api is null || sender is not Button { Tag: string field }) return;
        var label = field == "name" ? "Name" : "Your number";
        var input = new TextBox
        {
            Text = field == "name" ? NameBox.Text : PhoneBox.Text,
            PlaceholderText = label
        };
        var dialog = new ContentDialog
        {
            XamlRoot = Content.XamlRoot, Title = "Edit " + label.ToLowerInvariant(), Content = input,
            PrimaryButtonText = "Save", CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary
        };
        if (await dialog.ShowAsync() != ContentDialogResult.Primary) return;
        var reply = await api.Post("/api/setup/setting", new { field, value = input.Text.Trim() });
        SettingsNotice.Text = reply.Str("message");
        await LoadSettingsAsync(true);
    }
    private async void AccountAction_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        if (signedIn)
        {
            if (!await Dialog("Sign out of AgentDuet Team?", "Team recording will stop until another account is connected.", "Sign out", "Cancel")) return;
            var reply = await api.Post("/api/connector/signout", new { });
            SettingsNotice.Text = reply.Str("message");
            await LoadSettingsAsync(true);
        }
        else if (byKey) await ShowConnectorDialogAsync();
        else await ShowSignInDialogAsync();
    }
    private async Task ShowSignInDialogAsync()
    {
        if (api is null) return;
        var content = new StackPanel { Spacing = 13, Width = 390 };
        content.Children.Add(new Border
        {
            Width = 56, Height = 56, CornerRadius = new CornerRadius(14), Background = new SolidColorBrush(Windows.UI.Color.FromArgb(255, 91, 102, 187)),
            HorizontalAlignment = HorizontalAlignment.Center,
            Child = new TextBlock { Text = "T", FontSize = 28,
                Foreground = new SolidColorBrush(Windows.UI.Colors.White), HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center }
        });
        content.Children.Add(new TextBlock { Text = "Sign in to connect Team recording", TextWrapping = TextWrapping.Wrap,
            HorizontalAlignment = HorizontalAlignment.Center });
        var dialog = new ContentDialog
        {
            XamlRoot = Content.XamlRoot, Title = "AgentDuet Team", Content = content,
            PrimaryButtonText = "Sign in", SecondaryButtonText = "Use a connector and API key",
            CloseButtonText = "Cancel", DefaultButton = ContentDialogButton.Primary
        };
        var choice = await dialog.ShowAsync();
        if (choice == ContentDialogResult.Secondary) { await ShowConnectorDialogAsync(); return; }
        if (choice != ContentDialogResult.Primary) return;
        var reply = await api.Post("/api/connector/signin/open", new { });
        SettingsNotice.Text = reply.Bool("ok") ? "Complete sign-in in your browser. This window will update." : reply.Str("message");
        if (!reply.Bool("ok") && reply.Str("url").Length > 0) SettingsNotice.Text += " Open " + reply.Str("url");
    }
    private async Task ShowConnectorDialogAsync()
    {
        if (api is null) return;
        var uuid = new TextBox { Text = UuidBox.Text, PlaceholderText = "Connector UUID" };
        var key = new PasswordBox { PlaceholderText = "API key" };
        var content = new StackPanel { Spacing = 12, Width = 390 };
        content.Children.Add(new TextBlock { Text = "Enter your company connector and API key to connect Team recording.", TextWrapping = TextWrapping.Wrap });
        content.Children.Add(uuid);
        content.Children.Add(key);
        var dialog = new ContentDialog
        {
            XamlRoot = Content.XamlRoot, Title = "Connect with a key", Content = content,
            PrimaryButtonText = "Connect", SecondaryButtonText = "Back", CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary
        };
        var choice = await dialog.ShowAsync();
        if (choice == ContentDialogResult.Secondary) { await ShowSignInDialogAsync(); return; }
        if (choice != ContentDialogResult.Primary) return;
        var reply = await api.Post("/api/setup/connector", new { key = key.Password, uuid = uuid.Text.Trim() });
        key.Password = "";
        SettingsNotice.Text = reply.Str("message");
        if (!reply.Bool("ok")) await MessageAsync(reply.Str("message"));
        await LoadSettingsAsync(true);
    }
    private async void SaveAccount_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        var name = await api.Post("/api/setup/setting", new { field = "name", value = NameBox.Text });
        var phone = await api.Post("/api/setup/setting", new { field = "phone", value = PhoneBox.Text });
        SettingsNotice.Text = name.Str("message") + " " + phone.Str("message");
        await LoadSettingsAsync(false);
    }
    private async void SignIn_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        if (signedIn) { SettingsNotice.Text = "Already signed in. Sign out before switching accounts."; return; }
        var reply = await api.Post("/api/connector/signin/open", new { });
        SettingsNotice.Text = reply.Bool("ok") ? "Complete sign-in in your browser. This window will update." : reply.Str("message");
        if (!reply.Bool("ok") && reply.Str("url").Length > 0)
            SettingsNotice.Text += " Open " + reply.Str("url");
    }
    private async void SignOut_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        var reply = await api.Post("/api/connector/signout", new { });
        SettingsNotice.Text = reply.Str("message");
        await LoadSettingsAsync(false);
    }
    private async void Connect_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        if (signedIn) { SettingsNotice.Text = "Sign out before switching to a connector key."; return; }
        var reply = await api.Post("/api/setup/connector", new { key = KeyBox.Password, uuid = UuidBox.Text });
        KeyBox.Password = "";
        SettingsNotice.Text = reply.Str("message");
        await LoadSettingsAsync(false);
    }
    private async void ChooseFolder_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        using var chooser = new Forms.FolderBrowserDialog { Description = "Where should Team recordings go?", UseDescriptionForTitle = true };
        if (chooser.ShowDialog() != Forms.DialogResult.OK) return;
        var reply = await api.Post("/api/setup/setting", new { field = "recordings", value = chooser.SelectedPath });
        SettingsNotice.Text = reply.Str("message");
        await LoadSettingsAsync(false);
    }
    private async void Record_Toggled(object sender, RoutedEventArgs e)
    {
        if (loadingSettings || api is null) return;
        var reply = await api.Post("/api/setup/setting", new { field = "record_calls", value = RecordSwitch.IsOn ? "yes" : "no" });
        SettingsNotice.Text = reply.Str("message");
    }
    private async void Login_Toggled(object sender, RoutedEventArgs e)
    {
        if (loadingSettings || api is null) return;
        var reply = await api.Post("/api/setup/login-item", new { want = LoginSwitch.IsOn });
        SettingsNotice.Text = reply.Str("message");
    }
    private async void CheckUpdate_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        var reply = await api.Post("/api/about/check", new { });
        SettingsNotice.Text = reply.At("update").Str("note").Length > 0 ? reply.At("update").Str("note") :
            "No update notice. Private releases may be unavailable without repository access.";
    }
    private async void Terms_Click(object sender, RoutedEventArgs e)
    {
        if (api is not null) await ShowTermsAsync(await api.Get("/api/terms"));
    }
    private async void Finish_Click(object sender, RoutedEventArgs e)
    {
        if (api is null) return;
        var terms = await api.Get("/api/terms");
        if (!terms.Bool("agreed") && !await ShowTermsAsync(terms)) return;
        var reply = await api.Post("/api/handover", new { });
        SettingsNotice.Text = reply.Str("message");
        if (reply.Bool("ok"))
        {
            setupMode = false;
            FinishButton.Visibility = Visibility.Collapsed;
            Back_Click(sender, e);
            await RefreshAsync();
        }
    }
    private async Task<bool> ShowTermsAsync(JsonElement terms)
    {
        var body = new TextBlock
        {
            Text = "TERMS OF USE\n\n" + terms.Str("terms") + "\n\nPRIVACY POLICY\n\n" + terms.Str("privacy"),
            TextWrapping = TextWrapping.Wrap
        };
        var dialog = new ContentDialog
        {
            XamlRoot = Content.XamlRoot, Title = "AgentDuet Team terms and privacy",
            Content = new ScrollViewer { Content = body, MaxHeight = 500, Width = 620 },
            PrimaryButtonText = terms.Bool("agreed") ? "Close" : "I agree",
            CloseButtonText = terms.Bool("agreed") ? "" : "Not now",
            DefaultButton = ContentDialogButton.Primary
        };
        var choice = await dialog.ShowAsync();
        if (terms.Bool("agreed")) return true;
        if (choice != ContentDialogResult.Primary || api is null) return false;
        var reply = await api.Post("/api/terms", new { version = terms.Str("version") });
        if (!reply.Bool("ok")) await MessageAsync(reply.Str("message"));
        return reply.Bool("ok");
    }
    private async Task<bool> Dialog(string title, string body, string yes, string no)
    {
        var dialog = new ContentDialog
        {
            XamlRoot = Content.XamlRoot, Title = title, Content = body,
            PrimaryButtonText = yes, CloseButtonText = no,
            DefaultButton = ContentDialogButton.Close
        };
        return await dialog.ShowAsync() == ContentDialogResult.Primary;
    }
    private async Task MessageAsync(string message)
    {
        var dialog = new ContentDialog { XamlRoot = Content.XamlRoot, Title = "AgentDuet Team", Content = message, CloseButtonText = "OK" };
        await dialog.ShowAsync();
    }
    private async Task QuitAsync()
    {
        if (quitting) return;
        quitting = true;
        if (api is not null)
        {
            try { await api.Post("/api/quit", new { }); }
            catch (Exception) { /* The service may already be down. */ }
        }
        DispatcherQueue.TryEnqueue(() => { timer.Stop(); tray.Visible = false; tray.Dispose(); Close(); });
    }
}
