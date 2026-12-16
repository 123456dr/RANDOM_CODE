// 
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    int n, m, c;
    while(cin>>n>>m>>c && (n || m || c)){
        vector<vector<pair<pair<int, int>, int>>>val(n+1);
        for(int i=0;i<m;i++){
            int x, y, a, b;
            cin>>x>>y>>a>>b;
            val[x].push_back({{b, -a}, y});
            val[y].push_back({{b, -a}, x});
        }
        priority_queue<pair<pair<int, int>, int>>dq;
        vector<int>vis(n+1, 0);
        for(auto i:val[c]){
            dq.push({{i.first.first, i.first.second}, i.second});
        }
        vis[c] = 1;
        cout<<c<<" ";
        auto cmp = [&](auto a, auto b) -> bool{
            if(a.first.first == b.first.first){
                return a.first.second < b.first.second;
            }
            return a.first.first > b.first.first;
        };
      auto f = [&]() -> void{
        while(!dq.empty()){
            auto [fd, c1] = dq.top();
            dq.pop();
            if(vis[c1] != 1){
                vis[c1] = 1;
                cout<<c1<<" ";
                for(auto i:val[c1]){
                    if(vis[i.second] == 1)continue;
                    dq.push({{i.first.first, i.first.second}, i.second});
                }
            }
        }
    };
        f();
        // check all visited
        for(int i=1;i<=n;i++){
            if(vis[i] == 0){
                vis[i] = 1;
                cout<<i<<" ";
                for(auto i:val[i]){
                    if(vis[i.second] == 1)continue;
                    dq.push({{i.first.first, i.first.second}, i.second});
                }
                f();
            }
        }
        cout<<endl;
    }
    return;
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    //cin>>t;
    while(t--)solve();
    return 0;
}

/* TLE version
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    int n, m, c;
    while(cin>>n>>m>>c && (n || m || c)){
        vector<vector<pair<pair<int, int>, int>>>val(n+1);
        for(int i=0;i<m;i++){
            int x, y, a, b;
            cin>>x>>y>>a>>b;
            val[x].push_back({{b, a}, y});
            val[y].push_back({{b, a}, x});
        }
        deque<pair<pair<int, int>, int>>dq;
        vector<int>vis(n+1, 0);
        for(auto i:val[c]){
            dq.push_back({{i.first.first, i.first.second}, i.second});
        }
        vis[c] = 1;
        cout<<c<<" ";
        auto cmp = [&](auto a, auto b) -> bool{
            if(a.first.first == b.first.first){
                return a.first.second < b.first.second;
            }
            return a.first.first > b.first.first;
        };
      auto f = [&]() -> void{
        while(!dq.empty()){
            sort(dq.begin(), dq.end(), cmp);
            auto [fd, c1] = dq.front();
            dq.pop_front();
            if(vis[c1] != 1){
                vis[c1] = 1;
                cout<<c1<<" ";
                for(auto i:val[c1]){
                    if(vis[i.second] == 1)continue;
                    dq.push_back({{i.first.first, i.first.second}, i.second});
                }
            }
        }
    };
        f();
        // check all visited
        for(int i=1;i<=n;i++){
            if(vis[i] == 0){
                vis[i] = 1;
                cout<<i<<" ";
                for(auto i:val[i]){
                    if(vis[i.second] == 1)continue;
                    dq.push_back({{i.first.first, i.first.second}, i.second});
                }
                f();
            }
        }
        cout<<endl;
    }
    return;
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    //cin>>t;
    while(t--)solve();
    return 0;
}
*/