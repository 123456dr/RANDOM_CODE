// 
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    int n, m, city;
    while(cin>>n>>m>>city && (n || m || city)){
        vector<vector<pair<pair<int, int>, int>>>val(n+1);
        for(int i=0;i<m;i++){
            int a, b, c, d;
            cin>>a>>b>>c>>d;
            val[a].push_back({{d, -c}, b});
            val[b].push_back({{d, -c}, a});
        }
        priority_queue<pair<pair<int, int>, int>>pq;
        for(auto i:val[city]){
            pq.push({{i.first.first, i.first.second}, i.second});
        }
        vector<int>vis(n+1, 0);
        vis[city] = 1;
        cout<<city<<" ";
        while(!pq.empty()){
            auto [fd, x] = pq.top();
            pq.pop();
            if(vis[x])continue;
            vis[x] = 1;
            cout<<x<<" ";
            for(auto i:val[x]){
                if(vis[i.second] == 1)continue;
                pq.push({{i.first.first, i.first.second}, i.second});
            }
        }
        for(int i=1;i<=n;i++){
            if(vis[i] == 0){
                vis[i] = 1;
                cout<<i<<" ";
                for(auto ii:val[i]){
                    if(vis[ii.second] == 1)continue;
                    pq.push({{ii.first.first, ii.first.second}, ii.second});
                }
                while(!pq.empty()){
                    auto [fd, x] = pq.top();
                    pq.pop();
                    if(vis[x])continue;
                    vis[x] = 1;
                    cout<<x<<" ";
                    for(auto i:val[x]){
                        if(vis[i.second] == 1)continue;
                        pq.push({{i.first.first, i.first.second}, i.second});
                    }
                }
            }
        }
        
        cout<<endl;
    }
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    //cin>>t;
    while(t--)solve();
    return 0;
}